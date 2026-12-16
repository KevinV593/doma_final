"""Consultas de movimientos y resumen mensual (RF-50)."""
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum

from contratos.models import TipoContraparte
from propiedades.models import EstadoPropiedad, Propiedad
from usuarios.models import Rol

from .models import EstadoLiquidacion, LiquidacionComision, Movimiento, Periodo, TipoMovimiento

CERO = Decimal("0.00")


def propiedades_con_movimientos(usuario):
    """Administrador y Contador: todas las propiedades. Propietario: las de su titularidad vigente (RF-50)."""
    if usuario.rol in (Rol.ADMINISTRADOR, Rol.CONTADOR):
        return Propiedad.objects.all()
    if usuario.rol == Rol.PROPIETARIO:
        return Propiedad.objects.filter(titularidades__fin__isnull=True, titularidades__propietario=usuario)
    return Propiedad.objects.none()


def puede_registrar(usuario, propiedad):
    """Administrador o Propietario titular vigente, en una propiedad activa (RF-48)."""
    return usuario.rol in (Rol.ADMINISTRADOR, Rol.PROPIETARIO) and propiedad.estado == EstadoPropiedad.ACTIVA


def periodo_cerrado(propiedad, mes):
    return Periodo.objects.filter(propiedad=propiedad, mes=mes, cerrado_en__isnull=False).exists()


@dataclass
class Resumen:
    ingresos: Decimal
    egresos: Decimal
    comision: Decimal
    utilidad: Decimal
    provisional: bool
    cerrado: bool
    motivo_provisional: str = ""


def resumen_del_mes(propiedad, mes):
    """Utilidad neta = ingresos brutos − comisión − egresos operativos (RF-50, RF-55)."""
    periodo = Periodo.objects.filter(propiedad=propiedad, mes=mes).first()
    if periodo and periodo.cerrado:
        return Resumen(periodo.ingresos_brutos, periodo.egresos_operativos, periodo.comisiones,
                       periodo.utilidad_neta, provisional=False, cerrado=True)
    movimientos = Movimiento.objects.filter(propiedad=propiedad, periodo__mes=mes)
    ingresos = movimientos.filter(tipo=TipoMovimiento.INGRESO).aggregate(s=Sum("monto"))["s"] or CERO
    egresos = movimientos.filter(tipo=TipoMovimiento.EGRESO).aggregate(s=Sum("monto"))["s"] or CERO
    liquidaciones = LiquidacionComision.objects.filter(periodo__propiedad=propiedad, periodo__mes=mes)
    comision = liquidaciones.aggregate(s=Sum("comision"))["s"] or CERO
    motivo = ""
    if liquidaciones.filter(estado=EstadoLiquidacion.PENDIENTE_RECALCULO).exists():
        motivo = "Hay una comisión pendiente de recálculo."
    elif (
        movimientos.filter(es_cobro_alquiler=True, contrato__tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO)
        .exclude(contrato__liquidaciones__periodo__mes=mes)
        .exists()
    ):
        motivo = "Hay cobros de un contrato con administrador externo sin comisión liquidada."
    return Resumen(ingresos, egresos, comision, ingresos - comision - egresos,
                   provisional=bool(motivo), cerrado=False, motivo_provisional=motivo)
