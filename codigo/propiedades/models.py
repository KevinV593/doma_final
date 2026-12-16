from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeBoundary, RangeOperators
from django.db import models
from django.db.models import Q, Value

from comun.db import TsTzRange


class TipoPropiedad(models.TextChoices):
    CASA = "casa", "Casa"
    DEPARTAMENTO = "departamento", "Departamento"
    LOCAL_COMERCIAL = "local_comercial", "Local comercial"


class EstadoPropiedad(models.TextChoices):
    ACTIVA = "activa", "Activa"
    BAJA = "baja", "Dada de baja"


class Propiedad(models.Model):
    # Lo asigna un trigger de PostgreSQL al insertar: CAS-001, DEP-001, LOC-001 (RF-05).
    codigo = models.CharField("código", max_length=12, unique=True, editable=False, db_default=Value(""))
    tipo = models.CharField(max_length=15, choices=TipoPropiedad.choices)
    direccion = models.CharField("dirección", max_length=255)
    es_unidad = models.BooleanField("es unidad dentro de un edificio o conjunto", default=False)
    identificador_unidad = models.CharField("identificador de unidad", max_length=30, blank=True, default="")
    superficie_m2 = models.DecimalField("superficie (m²)", max_digits=12, decimal_places=2)
    valor_adquisicion = models.DecimalField("valor de adquisición (USD)", max_digits=14, decimal_places=2)
    anio_adquisicion = models.PositiveSmallIntegerField("año de adquisición")
    estado = models.CharField(max_length=6, choices=EstadoPropiedad.choices, default=EstadoPropiedad.ACTIVA)
    fecha_baja = models.DateTimeField(null=True, blank=True)
    baja_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "propiedad"
        verbose_name_plural = "propiedades"
        ordering = ["codigo"]
        constraints = [
            models.CheckConstraint(condition=Q(tipo__in=TipoPropiedad.values), name="propiedad_tipo_valido"),
            models.CheckConstraint(condition=Q(estado__in=EstadoPropiedad.values), name="propiedad_estado_valido"),
            models.CheckConstraint(condition=Q(superficie_m2__gt=0), name="propiedad_superficie_positiva"),
            models.CheckConstraint(condition=Q(valor_adquisicion__gte=0), name="propiedad_valor_no_negativo"),
            models.CheckConstraint(condition=Q(anio_adquisicion__gte=1900), name="propiedad_anio_minimo"),
            models.CheckConstraint(
                condition=(Q(es_unidad=True) & ~Q(identificador_unidad=""))
                | (Q(es_unidad=False) & Q(identificador_unidad="")),
                name="propiedad_identificador_si_es_unidad",
            ),
            models.CheckConstraint(
                condition=(Q(estado=EstadoPropiedad.BAJA) & Q(fecha_baja__isnull=False) & Q(baja_por__isnull=False))
                | (Q(estado=EstadoPropiedad.ACTIVA) & Q(fecha_baja__isnull=True) & Q(baja_por__isnull=True)),
                name="propiedad_datos_de_baja",
            ),
        ]

    def __str__(self):
        unidad = f", {self.identificador_unidad}" if self.identificador_unidad else ""
        return f"{self.codigo} · {self.direccion}{unidad}"

    @property
    def titularidad_vigente(self):
        return self.titularidades.filter(fin__isnull=True).first()


class Titularidad(models.Model):
    propiedad = models.ForeignKey(Propiedad, on_delete=models.CASCADE, related_name="titularidades")
    propietario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="titularidades",
        limit_choices_to={"rol": "propietario"},
    )
    inicio = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    fecha_efectiva = models.DateField("fecha efectiva")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "titularidad"
        verbose_name_plural = "titularidades"
        ordering = ["propiedad", "-inicio"]
        constraints = [
            models.CheckConstraint(condition=Q(fin__isnull=True) | Q(fin__gte=models.F("inicio")), name="titularidad_fechas_validas"),
            models.UniqueConstraint(fields=["propiedad"], condition=Q(fin__isnull=True), name="titularidad_vigente_unica"),
            ExclusionConstraint(
                name="titularidad_sin_solapes",
                expressions=[
                    ("propiedad", RangeOperators.EQUAL),
                    (TsTzRange("inicio", "fin", RangeBoundary()), RangeOperators.OVERLAPS),
                ],
            ),
        ]

    def __str__(self):
        return f"{self.propiedad.codigo} · {self.propietario} desde {self.fecha_efectiva}"
