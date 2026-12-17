import re
import unicodedata

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeBoundary, RangeOperators
from django.db import models
from django.db.models import F, Q

from comun.db import DateRange
from propiedades.models import Propiedad, Titularidad


def normalizar_nombre(nombre):
    """Minúsculas, sin tildes y sin espacios repetidos. PostgreSQL aplica la misma regla con un trigger."""
    texto = unicodedata.normalize("NFKD", nombre or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


class Contraparte(models.Model):
    """Base común de inquilinos y administradores externos. No tienen cuenta de acceso (RF-32)."""

    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, unique=True, editable=False)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = re.sub(r"\s+", " ", self.nombre).strip()
        self.nombre_normalizado = normalizar_nombre(self.nombre)
        super().save(*args, **kwargs)

    @classmethod
    def obtener_o_crear(cls, nombre):
        """Reutiliza la contraparte si el nombre coincide; si no, la registra (RF-32)."""
        existente = cls.objects.filter(nombre_normalizado=normalizar_nombre(nombre)).first()
        if existente:
            return existente, False
        nueva = cls(nombre=nombre)
        nueva.save()
        return nueva, True


class Inquilino(Contraparte):
    class Meta(Contraparte.Meta):
        verbose_name = "inquilino"
        verbose_name_plural = "inquilinos"


class AdministradorExterno(Contraparte):
    class Meta(Contraparte.Meta):
        verbose_name = "administrador externo"
        verbose_name_plural = "administradores externos"


class Modalidad(models.TextChoices):
    RENTA_FIJA = "renta_fija", "Renta fija"
    RENTA_TEMPORAL = "renta_temporal", "Renta temporal"
    ANTICRESIS = "anticresis", "Anticresis"


class TipoContraparte(models.TextChoices):
    INQUILINO = "inquilino", "Inquilino"
    ADMINISTRADOR_EXTERNO = "administrador_externo", "Administrador externo"


# La modalidad define con quién se firma: renta fija y anticresis con el inquilino, renta temporal con un
# administrador externo. El tipo de contraparte no se elige, se deduce de la modalidad.
CONTRAPARTE_POR_MODALIDAD = {
    Modalidad.RENTA_FIJA: TipoContraparte.INQUILINO,
    Modalidad.RENTA_TEMPORAL: TipoContraparte.ADMINISTRADOR_EXTERNO,
    Modalidad.ANTICRESIS: TipoContraparte.INQUILINO,
}


def tipo_contraparte_de(modalidad):
    """Tipo de contraparte que corresponde a la modalidad, o None si la modalidad no es válida."""
    try:
        return CONTRAPARTE_POR_MODALIDAD[Modalidad(modalidad)]
    except ValueError:
        return None


PORCENTAJES_COMISION = (20, 25, 30)


class Contrato(models.Model):
    propiedad = models.ForeignKey(Propiedad, on_delete=models.PROTECT, related_name="contratos")
    titularidad = models.ForeignKey(Titularidad, on_delete=models.PROTECT, related_name="contratos")
    modalidad = models.CharField(max_length=15, choices=Modalidad.choices)
    tipo_contraparte = models.CharField(max_length=21, choices=TipoContraparte.choices)
    inquilino = models.ForeignKey(Inquilino, on_delete=models.PROTECT, null=True, blank=True, related_name="contratos")
    administrador_externo = models.ForeignKey(
        AdministradorExterno, on_delete=models.PROTECT, null=True, blank=True, related_name="contratos"
    )
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True, help_text="Fecha de fin vigente (renovación o terminación).")
    monto_anticresis = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    plazo_meses = models.PositiveSmallIntegerField(null=True, blank=True)
    porcentaje_comision = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    terminado_en = models.DateTimeField(null=True, blank=True)
    terminado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "contrato"
        verbose_name_plural = "contratos"
        ordering = ["propiedad", "-fecha_inicio"]
        constraints = [
            models.CheckConstraint(condition=Q(modalidad__in=Modalidad.values), name="contrato_modalidad_valida"),
            models.CheckConstraint(
                condition=Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=F("fecha_inicio")),
                name="contrato_fin_no_anterior_al_inicio",
            ),
            models.CheckConstraint(
                condition=(
                    Q(tipo_contraparte=TipoContraparte.INQUILINO)
                    & Q(inquilino__isnull=False)
                    & Q(administrador_externo__isnull=True)
                )
                | (
                    Q(tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO)
                    & Q(administrador_externo__isnull=False)
                    & Q(inquilino__isnull=True)
                ),
                name="contrato_una_contraparte_segun_tipo",
            ),
            models.CheckConstraint(
                condition=(
                    Q(modalidad__in=[Modalidad.RENTA_FIJA, Modalidad.ANTICRESIS])
                    & Q(tipo_contraparte=TipoContraparte.INQUILINO)
                )
                | (Q(modalidad=Modalidad.RENTA_TEMPORAL) & Q(tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO)),
                name="contrato_contraparte_segun_modalidad",
            ),
            models.CheckConstraint(
                condition=(
                    Q(modalidad=Modalidad.ANTICRESIS)
                    & Q(monto_anticresis__gt=0)
                    & Q(plazo_meses__gt=0)
                    & Q(fecha_fin__isnull=False)
                )
                | (
                    ~Q(modalidad=Modalidad.ANTICRESIS)
                    & Q(monto_anticresis__isnull=True)
                    & Q(plazo_meses__isnull=True)
                ),
                name="contrato_datos_de_anticresis",
            ),
            models.CheckConstraint(
                condition=(
                    Q(modalidad=Modalidad.RENTA_TEMPORAL)
                    & Q(porcentaje_comision__isnull=False)
                    & Q(porcentaje_comision__in=PORCENTAJES_COMISION)
                )
                | (~Q(modalidad=Modalidad.RENTA_TEMPORAL) & Q(porcentaje_comision__isnull=True)),
                name="contrato_comision_segun_modalidad",
            ),
            models.CheckConstraint(
                condition=(Q(terminado_en__isnull=True) & Q(terminado_por__isnull=True))
                | (Q(terminado_en__isnull=False) & Q(terminado_por__isnull=False) & Q(fecha_fin__isnull=False)),
                name="contrato_datos_de_terminacion",
            ),
            # Destino de la referencia compuesta (contrato_id, propiedad_id) desde movimiento.
            models.UniqueConstraint(fields=["id", "propiedad"], name="contrato_id_propiedad_unico"),
            ExclusionConstraint(
                name="contrato_sin_superposicion",
                expressions=[
                    ("propiedad", RangeOperators.EQUAL),
                    (
                        DateRange("fecha_inicio", "fecha_fin", RangeBoundary(inclusive_lower=True, inclusive_upper=True)),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]

    def __str__(self):
        return f"{self.propiedad.codigo} · {self.get_modalidad_display()} · {self.contraparte} desde {self.fecha_inicio}"

    @property
    def contraparte(self):
        return self.inquilino or self.administrador_externo


class Entrega(models.TextChoices):
    CON_ENTREGA = "con_entrega", "Con entrega de bienes"
    SIN_ENTREGA = "sin_entrega", "Sin entrega de bienes"


class VersionContrato(models.Model):
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="versiones")
    titularidad = models.ForeignKey(Titularidad, on_delete=models.PROTECT, related_name="versiones_contrato")
    numero = models.PositiveSmallIntegerField("número")
    fecha_efectiva = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True)
    documento = models.FileField(upload_to="contratos/%Y/%m/")
    documento_nombre = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    entrega = models.CharField(max_length=11, choices=Entrega.choices)
    inventario_pendiente = models.BooleanField(default=False)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "versión de contrato"
        verbose_name_plural = "versiones de contrato"
        ordering = ["contrato", "numero"]
        constraints = [
            models.CheckConstraint(condition=Q(numero__gte=1), name="version_numero_desde_uno"),
            models.CheckConstraint(condition=Q(entrega__in=Entrega.values), name="version_entrega_valida"),
            models.CheckConstraint(
                condition=Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=F("fecha_efectiva")),
                name="version_fin_no_anterior",
            ),
            models.CheckConstraint(condition=Q(sha256__regex=r"^[0-9a-f]{64}$"), name="version_sha256_valido"),
            models.UniqueConstraint(fields=["contrato", "numero"], name="version_numero_unico"),
            models.UniqueConstraint(fields=["contrato", "fecha_efectiva"], name="version_fecha_efectiva_unica"),
        ]

    def __str__(self):
        return f"{self.contrato} · versión {self.numero}"
