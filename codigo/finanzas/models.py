from django.conf import settings
from django.db import models
from django.db.models import Q

from contratos.models import PORCENTAJES_COMISION, Contrato
from propiedades.models import Propiedad, Titularidad


def primer_dia_del_mes(fecha):
    return fecha.replace(day=1)


class Periodo(models.Model):
    """Mes financiero de una propiedad. Un mes sin fila se considera abierto (RF-49, RF-56)."""

    propiedad = models.ForeignKey(Propiedad, on_delete=models.PROTECT, related_name="periodos")
    mes = models.DateField(help_text="Primer día del mes.")
    cerrado_en = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Se guardan al cerrar; mientras el período está abierto se calculan.
    ingresos_brutos = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    egresos_operativos = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    comisiones = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    utilidad_neta = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    class Meta:
        verbose_name = "período"
        verbose_name_plural = "períodos"
        ordering = ["propiedad", "-mes"]
        constraints = [
            models.UniqueConstraint(fields=["propiedad", "mes"], name="periodo_unico_por_propiedad"),
            models.CheckConstraint(condition=Q(mes__day=1), name="periodo_inicio_de_mes"),
            models.CheckConstraint(
                condition=(
                    Q(cerrado_en__isnull=True)
                    & Q(cerrado_por__isnull=True)
                    & Q(ingresos_brutos__isnull=True)
                    & Q(egresos_operativos__isnull=True)
                    & Q(comisiones__isnull=True)
                    & Q(utilidad_neta__isnull=True)
                )
                | (
                    Q(cerrado_en__isnull=False)
                    & Q(cerrado_por__isnull=False)
                    & Q(ingresos_brutos__isnull=False)
                    & Q(egresos_operativos__isnull=False)
                    & Q(comisiones__isnull=False)
                    & Q(utilidad_neta__isnull=False)
                ),
                name="periodo_datos_de_cierre",
            ),
        ]

    def __str__(self):
        return f"{self.propiedad.codigo} · {self.mes:%Y-%m}"

    @property
    def cerrado(self):
        return self.cerrado_en is not None

    @classmethod
    def obtener(cls, propiedad, fecha):
        periodo, _ = cls.objects.get_or_create(propiedad=propiedad, mes=primer_dia_del_mes(fecha))
        return periodo


class TipoMovimiento(models.TextChoices):
    INGRESO = "ingreso", "Ingreso"
    EGRESO = "egreso", "Egreso"


class Movimiento(models.Model):
    propiedad = models.ForeignKey(Propiedad, on_delete=models.PROTECT, related_name="movimientos")
    # Un trigger lo asigna según la propiedad y el mes de la fecha (RF-49).
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="movimientos", editable=False)
    titularidad = models.ForeignKey(Titularidad, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=7, choices=TipoMovimiento.choices)
    # Todos los egresos son operativos (D-5).
    es_cobro_alquiler = models.BooleanField("cobro de alquiler", default=False)
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, null=True, blank=True, related_name="cobros")
    # Pago del daño de una incidencia: ingreso si paga el inquilino, egreso si paga el propietario.
    incidencia = models.ForeignKey(
        "inventario.Incidencia", on_delete=models.PROTECT, null=True, blank=True, related_name="pagos"
    )
    fecha = models.DateField()
    concepto = models.CharField(max_length=150)
    monto = models.DecimalField("monto (USD)", max_digits=14, decimal_places=2)
    comprobante = models.FileField(upload_to="comprobantes/%Y/%m/", blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "movimiento"
        verbose_name_plural = "movimientos"
        ordering = ["propiedad", "-fecha"]
        constraints = [
            models.CheckConstraint(condition=Q(tipo__in=TipoMovimiento.values), name="movimiento_tipo_valido"),
            models.CheckConstraint(condition=Q(monto__gt=0), name="movimiento_monto_positivo"),
            models.CheckConstraint(
                condition=Q(es_cobro_alquiler=False) | Q(tipo=TipoMovimiento.INGRESO),
                name="movimiento_cobro_es_ingreso",
            ),
            models.CheckConstraint(
                condition=(Q(es_cobro_alquiler=True) & Q(contrato__isnull=False))
                | (Q(es_cobro_alquiler=False) & Q(contrato__isnull=True)),
                name="movimiento_cobro_con_contrato",
            ),
            models.CheckConstraint(
                condition=Q(incidencia__isnull=True) | Q(es_cobro_alquiler=False),
                name="movimiento_pago_de_incidencia_no_es_cobro",
            ),
        ]

    def __str__(self):
        return f"{self.propiedad.codigo} · {self.fecha} · {self.concepto} · {self.monto}"

    def save(self, *args, **kwargs):
        self.periodo = Periodo.obtener(self.propiedad, self.fecha)
        super().save(*args, **kwargs)


class EstadoLiquidacion(models.TextChoices):
    VIGENTE = "vigente", "Vigente"
    PENDIENTE_RECALCULO = "pendiente_recalculo", "Pendiente de recálculo"


class LiquidacionComision(models.Model):
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="liquidaciones")
    periodo = models.ForeignKey(Periodo, on_delete=models.PROTECT, related_name="liquidaciones")
    base = models.DecimalField(max_digits=14, decimal_places=2)
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2)
    comision = models.DecimalField("comisión", max_digits=14, decimal_places=2)
    estado = models.CharField(max_length=19, choices=EstadoLiquidacion.choices, default=EstadoLiquidacion.VIGENTE)
    calculada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    calculada_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "liquidación de comisión"
        verbose_name_plural = "liquidaciones de comisión"
        ordering = ["periodo", "contrato"]
        constraints = [
            models.UniqueConstraint(fields=["contrato", "periodo"], name="liquidacion_unica_por_contrato_y_mes"),
            models.CheckConstraint(condition=Q(base__gte=0), name="liquidacion_base_no_negativa"),
            models.CheckConstraint(condition=Q(porcentaje__in=PORCENTAJES_COMISION), name="liquidacion_porcentaje_valido"),
            models.CheckConstraint(condition=Q(estado__in=EstadoLiquidacion.values), name="liquidacion_estado_valido"),
        ]

    def __str__(self):
        return f"{self.periodo} · contrato {self.contrato_id} · {self.comision}"
