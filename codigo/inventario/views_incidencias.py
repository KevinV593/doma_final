"""Incidencias de una propiedad (RF-41 a RF-47)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from comun.archivos import adjunto_del_formulario, descartar_adjunto_pendiente, obtener_adjunto_pendiente
from finanzas.consultas import puede_registrar
from propiedades.models import EstadoPropiedad

from .forms import AnularIncidenciaForm, IncidenciaForm
from .incidencias import anular_incidencia, guardar_incidencia
from .models import EstadoIncidencia, Incidencia
from .views import _propiedad

FILTROS = {"activa": EstadoIncidencia.ACTIVA, "anulada": EstadoIncidencia.ANULADA}


def _incidencias(propiedad):
    return Incidencia.objects.filter(propiedad=propiedad).select_related(
        "bien", "bien__zona", "version_contrato__contrato__inquilino",
        "version_contrato__contrato__administrador_externo", "registrado_por", "anulada_por", "titularidad",
    )


def _modificable(incidencia, propiedad):
    """Activa, de una propiedad activa y de la titularidad vigente (RF-18, RF-46, RF-47)."""
    vigente = propiedad.titularidad_vigente
    return (
        propiedad.estado == EstadoPropiedad.ACTIVA
        and incidencia.estado == EstadoIncidencia.ACTIVA
        and vigente is not None
        and incidencia.titularidad_id == vigente.pk
    )


def _exigir_modificable(incidencia, propiedad):
    if not _modificable(incidencia, propiedad):
        raise PermissionDenied("La incidencia solo puede consultarse.")


def _pagina(request, propiedad, **extra):
    filtro = request.GET.get("estado", "")
    incidencias = _incidencias(propiedad).order_by("-fecha_ocurrencia", "-registrado_en")
    if filtro in FILTROS:
        incidencias = incidencias.filter(estado=FILTROS[filtro])
    contexto = {
        "propiedad": propiedad,
        "incidencias": incidencias,
        "filtro": filtro if filtro in FILTROS else "",
        "gestionable": propiedad.estado == EstadoPropiedad.ACTIVA,
        "form_incidencia": IncidenciaForm(propiedad=propiedad),
        "incidencia_editada": None,
        "detalle": None,
        "anulada": None,
    }
    contexto.update(extra)
    if contexto["detalle"]:
        detalle = contexto["detalle"]
        contexto["detalle_modificable"] = _modificable(detalle, propiedad)
        contexto["pagos"] = list(detalle.pagos.select_related("periodo").order_by("fecha", "registrado_en"))
        contexto["total_pagado"] = sum(p.monto for p in contexto["pagos"])
        contexto["puede_pagar"] = (
            contexto["detalle_modificable"] and bool(detalle.responsable) and puede_registrar(request.user, propiedad)
        )
    return render(request, "inventario/incidencias.html", contexto)


def _volver(propiedad, incidencia=None):
    url = redirect("incidencias:listado", codigo=propiedad.codigo).url
    return redirect(f"{url}?ver={incidencia.pk}" if incidencia else url)


@login_required
def listado(request, codigo):
    """Incidencias por fecha de ocurrencia, desde la más reciente, con filtro por estado (RF-44).
    ?ver abre el detalle (RF-45); ?nueva, ?editar y ?anular abren sus ventanas."""
    propiedad = _propiedad(request, codigo)
    extra = {}
    if request.GET.get("ver", "").isdigit():
        extra = {"detalle": get_object_or_404(_incidencias(propiedad), pk=request.GET["ver"]), "ventana": "detalle"}
    elif propiedad.estado == EstadoPropiedad.ACTIVA:
        if request.GET.get("nueva") == "1":
            extra = {"ventana": "incidencia"}
        elif request.GET.get("editar", "").isdigit():
            incidencia = get_object_or_404(_incidencias(propiedad), pk=request.GET["editar"])
            _exigir_modificable(incidencia, propiedad)
            extra = {"ventana": "incidencia", "incidencia_editada": incidencia,
                     "form_incidencia": IncidenciaForm(instance=incidencia, propiedad=propiedad)}
        elif request.GET.get("anular", "").isdigit():
            incidencia = get_object_or_404(_incidencias(propiedad), pk=request.GET["anular"])
            _exigir_modificable(incidencia, propiedad)
            extra = {"ventana": "anular", "anulada": incidencia, "form_anular": AnularIncidenciaForm()}
    return _pagina(request, propiedad, **extra)


@login_required
@require_POST
def guardar(request, codigo, incidencia_id=None):
    """Registrar (RF-41 a RF-43) o editar (RF-46) una incidencia."""
    propiedad = _propiedad(request, codigo)
    if propiedad.estado != EstadoPropiedad.ACTIVA:
        raise PermissionDenied("La propiedad está dada de baja: sus incidencias solo pueden consultarse.")
    incidencia = None
    if incidencia_id:
        incidencia = get_object_or_404(_incidencias(propiedad), pk=incidencia_id)
        _exigir_modificable(incidencia, propiedad)
    adjunto = obtener_adjunto_pendiente(request, request.POST.get("factura_token"))
    form = IncidenciaForm(request.POST, request.FILES, instance=incidencia, propiedad=propiedad, adjunto=adjunto)
    valido = form.is_valid()
    adjunto = adjunto_del_formulario(request, form, "factura_archivo")
    if not valido:
        return _pagina(request, propiedad, form_incidencia=form, incidencia_editada=incidencia,
                       adjunto_factura=adjunto, ventana="incidencia")
    guardada = guardar_incidencia(form, adjunto, request.user)
    if adjunto:
        descartar_adjunto_pendiente(request, adjunto)
    version = guardada.version_contrato
    vinculo = (
        f"Quedó vinculada a la versión {version.numero} del contrato con {version.contrato.contraparte}."
        if version else "No había un contrato vigente en esa fecha."
    )
    messages.success(request, f"Incidencia {'actualizada' if incidencia else 'registrada'}. {vinculo}")
    return _volver(propiedad, guardada)


@login_required
@require_POST
def anular(request, codigo, incidencia_id):
    """Anulación con motivo; se conservan los datos y documentos (RF-47)."""
    propiedad = _propiedad(request, codigo)
    incidencia = get_object_or_404(_incidencias(propiedad), pk=incidencia_id)
    _exigir_modificable(incidencia, propiedad)
    form = AnularIncidenciaForm(request.POST)
    if not form.is_valid():
        return _pagina(request, propiedad, ventana="anular", anulada=incidencia, form_anular=form)
    anular_incidencia(incidencia, form.cleaned_data["motivo"], request.user)
    messages.success(request, f"La incidencia del {incidencia.fecha_ocurrencia:%d/%m/%Y} quedó anulada. Sus datos se conservan.")
    return _volver(propiedad, incidencia)


@login_required
def factura(request, codigo, incidencia_id):
    propiedad = _propiedad(request, codigo)
    incidencia = get_object_or_404(Incidencia, propiedad=propiedad, pk=incidencia_id)
    if not incidencia.factura:
        raise Http404("La incidencia no tiene factura.")
    nombre = incidencia.factura.name.rsplit("/", 1)[-1]
    return FileResponse(incidencia.factura.open("rb"), as_attachment=True, filename=nombre, content_type="application/pdf")
