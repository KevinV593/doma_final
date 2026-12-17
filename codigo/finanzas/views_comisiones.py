"""Comisiones del administrador externo (RF-53 a RF-55) y cierre del mes (RF-56)."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.formats import number_format
from django.views.decorators.http import require_POST

from contratos.models import PORCENTAJES_COMISION, Modalidad
from propiedades.models import Propiedad
from usuarios.models import Rol

from .comisiones import calcular, cerrar_periodo, contratos_con_administrador, guardar_liquidacion
from .consultas import periodo_cerrado
from .models import LiquidacionComision
from .views import MESES, _leer_mes, leer_mes_de_consulta, opciones_de_mes

ROLES_CONSULTA = (Rol.ADMINISTRADOR, Rol.CONTADOR)


class PorcentajeForm(forms.Form):
    porcentaje = forms.TypedChoiceField(
        label="Porcentaje de comisión", coerce=int, choices=[(p, f"{p} %") for p in PORCENTAJES_COMISION],
        error_messages={"required": "Elige 20 %, 25 % o 30 %.", "invalid_choice": "Elige 20 %%, 25 %% o 30 %%."},
    )


def _exigir(usuario, roles):
    if usuario.rol not in roles:
        raise PermissionDenied("Tu rol no tiene acceso a esta acción.")


def _url(nombre, propiedad, mes, **extra):
    consulta = f"propiedad={propiedad.codigo}&mes={mes:%Y-%m}" + "".join(f"&{k}={v}" for k, v in extra.items())
    return f"{reverse(nombre)}?{consulta}"


def _propiedad(request):
    # Solo la renta temporal lleva administrador externo y, por lo tanto, comisión.
    propiedades = Propiedad.objects.filter(contratos__modalidad=Modalidad.RENTA_TEMPORAL).distinct().order_by("codigo")
    codigo = request.GET.get("propiedad") or request.POST.get("propiedad")
    return propiedades, (get_object_or_404(propiedades, codigo=codigo) if codigo else propiedades.first())


@login_required
def comisiones(request):
    """Porcentaje por contrato con administrador externo y cálculo del mes (RF-53, RF-54)."""
    _exigir(request.user, ROLES_CONSULTA)
    propiedades, propiedad = _propiedad(request)
    mes = leer_mes_de_consulta(request.GET)
    contexto = {"propiedades": propiedades, "propiedad": propiedad, "mes": mes,
                "mes_texto": f"{MESES[mes.month - 1]} de {mes.year}", **opciones_de_mes(mes)}
    if propiedad is None:
        return render(request, "finanzas/comisiones.html", contexto)
    es_admin = request.user.rol == Rol.ADMINISTRADOR
    cerrado = periodo_cerrado(propiedad, mes)
    contratos = list(contratos_con_administrador(propiedad))
    liquidaciones = {l.contrato_id: l for l in LiquidacionComision.objects.filter(periodo__propiedad=propiedad, periodo__mes=mes)}
    for c in contratos:
        c.calculo = calcular(c, mes)
        c.liquidacion = liquidaciones.get(c.pk)
    contexto.update({
        "contratos": contratos,
        "con_actividad": [c for c in contratos if c.calculo["cobros"] or c.liquidacion],
        "cerrado": cerrado,
        "es_admin": es_admin,
        "puede_gestionar": es_admin and not cerrado,
    })
    if es_admin:
        if request.GET.get("porcentaje", "").isdigit():
            contrato = get_object_or_404(contratos_con_administrador(propiedad), pk=request.GET["porcentaje"])
            contexto.update(ventana="porcentaje", contrato_editado=contrato,
                            form_porcentaje=PorcentajeForm(initial={"porcentaje": int(contrato.porcentaje_comision or 20)}))
        elif request.GET.get("calcular", "").isdigit() and not cerrado:
            contrato = next((c for c in contratos if c.pk == int(request.GET["calcular"])), None)
            if contrato is None:
                raise PermissionDenied("Contrato no válido.")
            contexto.update(ventana="calcular", contrato_calculado=contrato)
    return render(request, "finanzas/comisiones.html", contexto)


@login_required
@require_POST
def configurar_porcentaje(request, contrato_id):
    """Solo el Administrador registra el porcentaje acordado: 20, 25 o 30 % (RF-53)."""
    _exigir(request.user, (Rol.ADMINISTRADOR,))
    _, propiedad = _propiedad(request)
    contrato = get_object_or_404(contratos_con_administrador(propiedad), pk=contrato_id)
    mes = _leer_mes(request.POST.get("mes"))
    form = PorcentajeForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["porcentaje"][0])
        return redirect(_url("finanzas:comisiones", propiedad, mes, porcentaje=contrato.pk))
    anterior = contrato.porcentaje_comision
    contrato.porcentaje_comision = form.cleaned_data["porcentaje"]
    contrato.save(update_fields=["porcentaje_comision"])
    texto = f"Porcentaje de {contrato.contraparte}: {contrato.porcentaje_comision} %."
    if anterior and anterior != contrato.porcentaje_comision:
        texto += " Las liquidaciones de meses abiertos quedaron pendientes de recálculo."
    messages.success(request, texto)
    return redirect(_url("finanzas:comisiones", propiedad, mes))


@login_required
@require_POST
def liquidar(request, contrato_id):
    """Confirmar la liquidación revisada (RF-55)."""
    _exigir(request.user, (Rol.ADMINISTRADOR,))
    _, propiedad = _propiedad(request)
    contrato = get_object_or_404(contratos_con_administrador(propiedad), pk=contrato_id)
    mes = _leer_mes(request.POST.get("mes"))
    try:
        liquidacion = guardar_liquidacion(contrato, mes, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect(_url("finanzas:comisiones", propiedad, mes))
    if liquidacion:
        monto = number_format(liquidacion.comision, 2, use_l10n=True, force_grouping=True)
        messages.success(request, f"Comisión de {contrato.contraparte} liquidada: USD {monto}.")
    else:
        messages.success(request, f"{contrato.contraparte} no tiene cobros en el mes: la comisión es cero y no se registra liquidación.")
    return redirect(_url("finanzas:comisiones", propiedad, mes))


@login_required
@require_POST
def cerrar(request, codigo):
    """Cierre del período mensual, solo Administrador (RF-56)."""
    _exigir(request.user, (Rol.ADMINISTRADOR,))
    propiedad = get_object_or_404(Propiedad, codigo=codigo)
    mes = _leer_mes(request.POST.get("mes"))
    try:
        cerrar_periodo(propiedad, mes, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect(_url("finanzas:movimientos", propiedad, mes))
    messages.success(request, f"{MESES[mes.month - 1].capitalize()} de {mes.year} quedó cerrado. Sus movimientos y liquidaciones son solo de consulta.")
    return redirect(_url("finanzas:movimientos", propiedad, mes))

