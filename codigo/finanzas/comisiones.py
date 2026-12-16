"""Liquidación de comisiones (RF-53 a RF-55) y cierre del período (RF-56)."""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from contratos.models import Contrato, TipoContraparte

from .consultas import resumen_del_mes
from .models import LiquidacionComision, Movimiento, Periodo

CERO = Decimal("0.00")


def contratos_con_administrador(propiedad):
    return (
        Contrato.objects.filter(propiedad=propiedad, tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO)
        .select_related("administrador_externo")
        .order_by("-fecha_inicio")
    )


def cobros_del_mes(contrato, mes):
    """Cobros de alquiler del contrato cuya fecha cae en el mes (RF-54)."""
    return Movimiento.objects.filter(contrato=contrato, es_cobro_alquiler=True, periodo__mes=mes).order_by("fecha")


def calcular(contrato, mes):
    """Base = suma de cobros del mes; comisión = base × porcentaje (RF-54)."""
    cobros = list(cobros_del_mes(contrato, mes))
    base = sum((c.monto for c in cobros), CERO)
    porcentaje = contrato.porcentaje_comision
    comision = (base * porcentaje / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) if porcentaje else None
    return {"cobros": cobros, "base": base, "porcentaje": porcentaje, "comision": comision}


def guardar_liquidacion(contrato, mes, usuario):
    """Una sola liquidación por contrato y mes: se crea o se actualiza la misma (RF-55).
    Sin cobros en el mes no hay liquidación y la comisión es cero (RF-54)."""
    if not contrato.porcentaje_comision:
        raise ValidationError("Configura primero el porcentaje de comisión del contrato.")
    with transaction.atomic():
        periodo = Periodo.obtener(contrato.propiedad, mes)
        periodo = Periodo.objects.select_for_update().get(pk=periodo.pk)
        if periodo.cerrado:
            raise ValidationError("El período está cerrado: la liquidación solo puede consultarse.")
        resultado = calcular(contrato, mes)
        existente = LiquidacionComision.objects.filter(contrato=contrato, periodo=periodo).first()
        if resultado["base"] == 0:
            if existente:
                existente.delete()
            return None
        liquidacion = existente or LiquidacionComision(contrato=contrato, periodo=periodo)
        liquidacion.base = resultado["base"]
        liquidacion.porcentaje = resultado["porcentaje"]
        liquidacion.comision = resultado["comision"]
        liquidacion.estado = "vigente"
        liquidacion.calculada_por = usuario
        liquidacion.save()
    return liquidacion


def motivos_para_no_cerrar(propiedad, mes):
    resumen = resumen_del_mes(propiedad, mes)
    return [resumen.motivo_provisional] if resumen.provisional else []


def cerrar_periodo(propiedad, mes, usuario):
    """Guarda los totales, la fecha y el responsable; después el mes es solo de consulta (RF-56)."""
    motivos = motivos_para_no_cerrar(propiedad, mes)
    if motivos:
        raise ValidationError(f"No se puede cerrar el mes: {motivos[0]}")
    try:
        with transaction.atomic():
            periodo = Periodo.obtener(propiedad, mes)
            periodo = Periodo.objects.select_for_update().get(pk=periodo.pk)
            if periodo.cerrado:
                raise ValidationError("El período ya está cerrado.")
            resumen = resumen_del_mes(propiedad, mes)
            periodo.ingresos_brutos = resumen.ingresos
            periodo.egresos_operativos = resumen.egresos
            periodo.comisiones = resumen.comision
            periodo.utilidad_neta = resumen.utilidad
            periodo.cerrado_en = timezone.now()
            periodo.cerrado_por = usuario
            periodo.save()
    except IntegrityError as error:
        raise ValidationError(f"No se puede cerrar el mes: {error}".split("\n")[0]) from error
    return periodo


