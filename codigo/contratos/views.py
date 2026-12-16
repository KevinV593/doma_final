"""Contratos de una propiedad: registro, versiones, consulta y terminación (RF-31 a RF-40, RF-57)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Prefetch
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from inventario.models import EstadoInventario
from propiedades.consultas import propiedades_consultables
from propiedades.models import EstadoPropiedad
from usuarios.models import Rol

from .forms import ContratoForm, VersionForm
from .models import AdministradorExterno, Contrato, Entrega, Inquilino, Modalidad, TipoContraparte, VersionContrato
from .servicios import (
    EstadoContrato,
    bienes_actuales,
    descartar_adjunto_pendiente,
    estado_contrato,
    guardar_adjunto_pendiente,
    obtener_adjunto_pendiente,
    registrar_contrato,
    registrar_version,
    terminar_contrato,
)


def _propiedad(request, codigo):
    """Administrador o Propietario titular vigente (RF-31). El titular anterior ya no accede (RF-18)."""
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        raise PermissionDenied("Tu rol no tiene acceso a los contratos.")
    return get_object_or_404(
        propiedades_consultables(request.user).select_related("inventario"), codigo=codigo
    )


def _exigir_activa(propiedad):
    if propiedad.estado != EstadoPropiedad.ACTIVA:
        raise PermissionDenied("La propiedad está dada de baja: sus contratos solo pueden consultarse.")


def _contrato(propiedad, contrato_id):
    return get_object_or_404(Contrato.objects.filter(propiedad=propiedad), pk=contrato_id)


def _pagina(request, propiedad, **extra):
    hoy = timezone.localdate()
    contratos = list(
        Contrato.objects.filter(propiedad=propiedad)
        .select_related("inquilino", "administrador_externo", "terminado_por", "registrado_por")
        .prefetch_related(
            Prefetch("versiones", queryset=VersionContrato.objects.select_related("registrado_por").order_by("-numero"))
        )
        .order_by("-fecha_inicio")
    )
    for c in contratos:
        c.estado = estado_contrato(c, hoy)
        c.estado_texto = EstadoContrato.TEXTOS[c.estado]
        c.version_actual = next((v for v in c.versiones.all() if v.fecha_efectiva <= hoy), None)
        c.ultima_version = c.versiones.all()[0] if c.versiones.all() else None
    activa = propiedad.estado == EstadoPropiedad.ACTIVA
    vigente = next((c for c in contratos if c.estado == EstadoContrato.VIGENTE), None)
    contexto = {
        "propiedad": propiedad,
        "titular": propiedad.titularidad_vigente,
        "inventario": propiedad.inventario,
        "contratos": contratos,
        "vigente": vigente,
        "gestionable": activa,
        "hoy": hoy,
        "bienes": list(bienes_actuales(propiedad)),
        "modalidades": Modalidad,
        "inquilinos": Inquilino.objects.order_by("nombre").values_list("nombre", flat=True),
        "administradores": AdministradorExterno.objects.order_by("nombre").values_list("nombre", flat=True),
        "form_contrato": ContratoForm(propiedad=propiedad, initial={"tipo_contraparte": TipoContraparte.INQUILINO}),
        "contrato_editado": None,
        "form_version": None,
    }
    contexto.update(extra)
    return render(request, "contratos/contratos.html", contexto)


def _volver(propiedad):
    return redirect("contratos:listado", codigo=propiedad.codigo)


def _adjunto(request, form):
    """Guarda el PDF recién validado para no pedirlo otra vez, o recupera el que ya estaba en espera."""
    archivo = form.cleaned_data.get("documento") if hasattr(form, "cleaned_data") else None
    if archivo:
        anterior = form.adjunto
        form.adjunto = guardar_adjunto_pendiente(request, archivo)
        if anterior:
            descartar_adjunto_pendiente(request, anterior)
    return form.adjunto


@login_required
def listado(request, codigo):
    """Contratos de la propiedad con sus versiones (RF-39). ?nuevo=1 abre el registro; ?version=<id>, la renovación."""
    propiedad = _propiedad(request, codigo)
    extra = {}
    if propiedad.estado == EstadoPropiedad.ACTIVA:
        if request.GET.get("nuevo") == "1":
            extra = {"ventana": "contrato"}
        elif request.GET.get("version", "").isdigit():
            contrato = _contrato(propiedad, request.GET["version"])
            if not contrato.terminado_en:
                extra = {"ventana": "version", "contrato_editado": contrato, "form_version": VersionForm(contrato=contrato)}
    return _pagina(request, propiedad, **extra)


@login_required
@require_POST
def registrar(request, codigo):
    """Registro con revisión previa (RF-37) y guardado en una sola operación."""
    propiedad = _propiedad(request, codigo)
    _exigir_activa(propiedad)
    adjunto = obtener_adjunto_pendiente(request, request.POST.get("documento_token"))
    form = ContratoForm(request.POST, request.FILES, propiedad=propiedad, adjunto=adjunto)
    valido = form.is_valid()
    adjunto = _adjunto(request, form)
    if not valido:
        return _pagina(request, propiedad, form_contrato=form, adjunto_contrato=adjunto, ventana="contrato")
    datos = form.cleaned_data
    if request.POST.get("paso") == "revisar":
        return _pagina(
            request, propiedad, form_contrato=form, adjunto_contrato=adjunto, ventana="confirmar_contrato",
            resumen=datos, inventario_pendiente=propiedad.inventario.estado == EstadoInventario.PENDIENTE_REVISION,
            modalidad_texto=Modalidad(datos["modalidad"]).label,
            tipo_texto=TipoContraparte(datos["tipo_contraparte"]).label,
            entrega_texto=Entrega(datos["entrega"]).label,
        )
    try:
        contrato = registrar_contrato(propiedad, datos, adjunto, request.user)
    except ValidationError as error:
        form.add_error(None, error.messages[0])
        return _pagina(request, propiedad, form_contrato=form, adjunto_contrato=adjunto, ventana="contrato")
    descartar_adjunto_pendiente(request, adjunto)
    messages.success(
        request,
        f"Contrato registrado con {contrato.contraparte} ({contrato.get_modalidad_display().lower()}). "
        f"El PDF quedó como versión 1.",
    )
    return _volver(propiedad)


@login_required
@require_POST
def nueva_version(request, codigo, contrato_id):
    """Renovación o modificación contractual (RF-40)."""
    propiedad = _propiedad(request, codigo)
    _exigir_activa(propiedad)
    contrato = _contrato(propiedad, contrato_id)
    if contrato.terminado_en:
        messages.error(request, "El contrato fue terminado: no admite nuevas versiones.")
        return _volver(propiedad)
    adjunto = obtener_adjunto_pendiente(request, request.POST.get("documento_token"))
    form = VersionForm(request.POST, request.FILES, contrato=contrato, adjunto=adjunto)
    valido = form.is_valid()
    adjunto = _adjunto(request, form)
    contexto = {"form_version": form, "contrato_editado": contrato, "adjunto_version": adjunto}
    if not valido:
        return _pagina(request, propiedad, ventana="version", **contexto)
    datos = form.cleaned_data
    if request.POST.get("paso") == "revisar":
        return _pagina(
            request, propiedad, ventana="confirmar_version", resumen=datos,
            inventario_pendiente=propiedad.inventario.estado == EstadoInventario.PENDIENTE_REVISION,
            entrega_texto=Entrega(datos["entrega"]).label, **contexto,
        )
    try:
        version = registrar_version(contrato, datos, adjunto, request.user)
    except ValidationError as error:
        form.add_error(None, error.messages[0])
        return _pagina(request, propiedad, ventana="version", **contexto)
    descartar_adjunto_pendiente(request, adjunto)
    messages.success(
        request,
        f"Versión {version.numero} registrada para el contrato con {contrato.contraparte}. "
        f"Surte efecto desde el {version.fecha_efectiva:%d/%m/%Y}.",
    )
    return _volver(propiedad)


@login_required
@require_POST
def terminar(request, codigo, contrato_id):
    """Terminación de un contrato vigente: su fecha de fin pasa a ser hoy (RF-57)."""
    propiedad = _propiedad(request, codigo)
    _exigir_activa(propiedad)
    contrato = _contrato(propiedad, contrato_id)
    try:
        terminar_contrato(contrato, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return _volver(propiedad)
    messages.success(
        request,
        f"El contrato con {contrato.contraparte} quedó terminado con fecha de fin {timezone.localdate():%d/%m/%Y}.",
    )
    return _volver(propiedad)


@login_required
def descargar_pdf(request, codigo, contrato_id, numero):
    """Descarga del PDF de una versión (RF-39). Solo con acceso a la propiedad."""
    propiedad = _propiedad(request, codigo)
    version = get_object_or_404(VersionContrato, contrato__propiedad=propiedad, contrato_id=contrato_id, numero=numero)
    return FileResponse(version.documento.open("rb"), as_attachment=True, filename=version.documento_nombre,
                        content_type="application/pdf")
