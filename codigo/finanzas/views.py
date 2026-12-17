"""Movimientos por propiedad y mes (RF-48 a RF-52)."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comun.archivos import adjunto_del_formulario, descartar_adjunto_pendiente, leer_adjunto, obtener_adjunto_pendiente
from inventario.models import EstadoIncidencia, Incidencia
from usuarios.models import Rol

from .consultas import periodo_cerrado, propiedades_con_movimientos, puede_registrar, resumen_del_mes
from .forms import MovimientoForm
from .models import Movimiento, Periodo, primer_dia_del_mes

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def opciones_de_mes(mes):
    """Listas del selector de mes y año en español."""
    hoy = timezone.localdate()
    return {
        "meses_opciones": list(enumerate(MESES, 1)),
        "anios_opciones": list(range(min(2020, mes.year), max(hoy.year, mes.year) + 2)),
    }


def leer_mes_de_consulta(get):
    """El mes llega como «mes=AAAA-MM» o, sin JavaScript, como las dos listas mes_a y mes_m."""
    if get.get("mes_a") and get.get("mes_m"):
        return _leer_mes(f"{get['mes_a']}-{get['mes_m']}")
    return _leer_mes(get.get("mes"))


def _leer_mes(texto):
    try:
        anio, mes = (int(p) for p in (texto or "").split("-"))
        return date(anio, mes, 1)
    except (ValueError, TypeError):
        return primer_dia_del_mes(timezone.localdate())


def _propiedad(request, codigo):
    propiedades = propiedades_con_movimientos(request.user)
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.CONTADOR, Rol.PROPIETARIO):
        raise PermissionDenied("Tu rol no tiene acceso a los movimientos.")
    return get_object_or_404(propiedades, codigo=codigo)


def _modificable(movimiento, propiedad, usuario):
    """Período abierto, propiedad activa y registro de la titularidad vigente (RF-18, RF-51, RF-52)."""
    vigente = propiedad.titularidad_vigente
    return (
        puede_registrar(usuario, propiedad)
        and vigente is not None
        and movimiento.titularidad_id == vigente.pk
        and not periodo_cerrado(propiedad, movimiento.periodo.mes)
    )


def _url(propiedad, mes, **extra):
    consulta = f"propiedad={propiedad.codigo}&mes={mes:%Y-%m}"
    consulta += "".join(f"&{k}={v}" for k, v in extra.items())
    return f"{reverse('finanzas:movimientos')}?{consulta}"


def _pagina(request, propiedad, mes, **extra):
    movimientos = list(
        Movimiento.objects.filter(propiedad=propiedad, periodo__mes=mes)
        .select_related("periodo", "contrato__inquilino", "contrato__administrador_externo", "registrado_por", "incidencia")
        .order_by("fecha", "registrado_en")
    )
    for m in movimientos:
        m.modificable = _modificable(m, propiedad, request.user) if propiedad else False
    cerrado = periodo_cerrado(propiedad, mes)
    contexto = {
        "propiedades": propiedades_con_movimientos(request.user).order_by("codigo"),
        "propiedad": propiedad,
        "mes": mes,
        "mes_texto": f"{MESES[mes.month - 1]} de {mes.year}",
        **opciones_de_mes(mes),
        "movimientos": movimientos,
        "resumen": resumen_del_mes(propiedad, mes),
        "cerrado": cerrado,
        "puede_registrar": puede_registrar(request.user, propiedad),
        "puede_cerrar": request.user.rol == Rol.ADMINISTRADOR and not cerrado,
        "periodo": Periodo.objects.filter(propiedad=propiedad, mes=mes).select_related("cerrado_por").first(),
        "form_movimiento": MovimientoForm(propiedad=propiedad, initial={"fecha": _fecha_sugerida(mes)}),
        "movimiento_editado": None,
        "eliminado": None,
    }
    contexto.update(extra)
    return render(request, "finanzas/movimientos.html", contexto)


def _form_pago_incidencia(propiedad, incidencia_id):
    """Formulario prellenado con el pago del daño de una incidencia (tipo según quién paga)."""
    incidencia = get_object_or_404(
        Incidencia.objects.filter(estado=EstadoIncidencia.ACTIVA).exclude(responsable=""),
        pk=incidencia_id, propiedad=propiedad,
    )
    pagado = incidencia.pagos.aggregate(total=Sum("monto"))["total"] or 0
    pendiente = (incidencia.monto_danio or 0) - pagado
    return MovimientoForm(
        propiedad=propiedad,
        initial={
            "incidencia": incidencia.pk,
            "tipo": MovimientoForm.tipo_de_pago(incidencia),
            "fecha": timezone.localdate(),
            "concepto": f"Incidencia del {incidencia.fecha_ocurrencia:%d/%m/%Y}: {incidencia.descripcion}"[:150],
            "monto": pendiente if pendiente > 0 else None,
        },
    )


def _fecha_sugerida(mes):
    hoy = timezone.localdate()
    return hoy if primer_dia_del_mes(hoy) == mes else mes


@login_required
def movimientos(request):
    """Movimientos y resumen de una propiedad en un mes (RF-50). ?nuevo, ?editar y ?eliminar abren ventanas."""
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.CONTADOR, Rol.PROPIETARIO):
        raise PermissionDenied("Tu rol no tiene acceso a los movimientos.")
    propiedades = propiedades_con_movimientos(request.user).order_by("codigo")
    codigo = request.GET.get("propiedad")
    propiedad = get_object_or_404(propiedades, codigo=codigo) if codigo else propiedades.first()
    mes = leer_mes_de_consulta(request.GET)
    if propiedad is None:
        return render(request, "finanzas/movimientos.html", {"propiedad": None, "mes": mes})
    extra = {}
    if request.GET.get("nuevo") == "1":
        extra = {"ventana": "movimiento"}
        if request.GET.get("incidencia", "").isdigit():
            extra["form_movimiento"] = _form_pago_incidencia(propiedad, request.GET["incidencia"])
            mes = primer_dia_del_mes(timezone.localdate())
    for clave in ("editar", "eliminar"):
        if request.GET.get(clave, "").isdigit():
            movimiento = get_object_or_404(Movimiento.objects.select_related("periodo"), pk=request.GET[clave], propiedad=propiedad)
            if not _modificable(movimiento, propiedad, request.user):
                raise PermissionDenied("El movimiento solo puede consultarse.")
            if clave == "editar":
                extra = {"ventana": "movimiento", "movimiento_editado": movimiento,
                         "form_movimiento": MovimientoForm(instance=movimiento, propiedad=propiedad)}
            else:
                extra = {"ventana": "eliminar", "eliminado": movimiento}
    return _pagina(request, propiedad, mes, **extra)


@login_required
@require_POST
def guardar(request, codigo, movimiento_id=None):
    """Registrar (RF-48, RF-49) o corregir (RF-51) un movimiento."""
    propiedad = _propiedad(request, codigo)
    if not puede_registrar(request.user, propiedad):
        raise PermissionDenied("Solo el Administrador o el titular vigente registran movimientos de una propiedad activa.")
    movimiento = None
    if movimiento_id:
        movimiento = get_object_or_404(Movimiento.objects.select_related("periodo"), pk=movimiento_id, propiedad=propiedad)
        if not _modificable(movimiento, propiedad, request.user):
            raise PermissionDenied("El movimiento solo puede consultarse.")
    adjunto = obtener_adjunto_pendiente(request, request.POST.get("comprobante_token"))
    form = MovimientoForm(request.POST, request.FILES, instance=movimiento, propiedad=propiedad, adjunto=adjunto)
    valido = form.is_valid()
    adjunto = adjunto_del_formulario(request, form, "comprobante_archivo")
    mes = _leer_mes(request.POST.get("mes_vista"))
    if not valido:
        return _pagina(request, propiedad, mes, form_movimiento=form, movimiento_editado=movimiento,
                       adjunto_comprobante=adjunto, ventana="movimiento")
    with transaction.atomic():
        nuevo = form.save(commit=False)
        if not movimiento:
            nuevo.titularidad = propiedad.titularidad_vigente
            nuevo.registrado_por = request.user
        if adjunto:
            nuevo.comprobante.save(adjunto["nombre"], leer_adjunto(adjunto), save=False)
        elif not movimiento and nuevo.incidencia_id and nuevo.incidencia.factura:
            # Sin comprobante propio, el pago usa la factura de la incidencia.
            with nuevo.incidencia.factura.open("rb") as factura:
                nuevo.comprobante.save(factura.name.rsplit("/", 1)[-1], factura, save=False)
        nuevo.save()
    if adjunto:
        descartar_adjunto_pendiente(request, adjunto)
    mes_nuevo = primer_dia_del_mes(nuevo.fecha)
    texto = f"Movimiento {'corregido' if movimiento else 'registrado'} en {MESES[mes_nuevo.month - 1]} de {mes_nuevo.year}."
    if movimiento and form.mes_anterior != mes_nuevo:
        texto += " Se actualizaron los totales de ambos meses."
    messages.success(request, texto)
    return redirect(_url(propiedad, mes_nuevo))


@login_required
@require_POST
def eliminar(request, codigo, movimiento_id):
    """Eliminar un movimiento registrado por error en un período abierto (RF-52)."""
    propiedad = _propiedad(request, codigo)
    movimiento = get_object_or_404(Movimiento.objects.select_related("periodo"), pk=movimiento_id, propiedad=propiedad)
    if not _modificable(movimiento, propiedad, request.user):
        raise PermissionDenied("El movimiento solo puede consultarse.")
    mes = movimiento.periodo.mes
    concepto = movimiento.concepto
    movimiento.delete()
    messages.success(request, f"Se eliminó el movimiento «{concepto}». Los totales del mes se actualizaron.")
    return redirect(_url(propiedad, mes))


@login_required
def comprobante(request, codigo, movimiento_id):
    propiedad = _propiedad(request, codigo)
    movimiento = get_object_or_404(Movimiento, pk=movimiento_id, propiedad=propiedad)
    if not movimiento.comprobante:
        raise Http404("El movimiento no tiene comprobante.")
    nombre = movimiento.comprobante.name.rsplit("/", 1)[-1]
    return FileResponse(movimiento.comprobante.open("rb"), as_attachment=True, filename=nombre,
                        content_type="application/pdf")
