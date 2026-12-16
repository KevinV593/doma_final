from django.conf import settings
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Lower
from django.db.models.lookups import Exact

from contratos.models import VersionContrato
from propiedades.models import Propiedad, Titularidad


class EstadoInventario(models.TextChoices):
    PENDIENTE_REVISION = "pendiente_revision", "Pendiente de revisión"
    SIN_BIENES = "sin_bienes", "Sin bienes"
    CON_BIENES = "con_bienes", "Con bienes"


class Inventario(models.Model):
    """Registro actual de bienes de la propiedad (uno por propiedad, RF-20)."""

    propiedad = models.OneToOneField(Propiedad, on_delete=models.CASCADE, related_name="inventario")
    estado = models.CharField(max_length=18, choices=EstadoInventario.choices, default=EstadoInventario.PENDIENTE_REVISION)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "inventario"
        verbose_name_plural = "inventarios"
        constraints = [
            models.CheckConstraint(condition=Q(estado__in=EstadoInventario.values), name="inventario_estado_valido"),
        ]

    def __str__(self):
        return f"Inventario de {self.propiedad.codigo}"


class Zona(models.Model):
    inventario = models.ForeignKey(Inventario, on_delete=models.CASCADE, related_name="zonas")
    nombre = models.CharField(max_length=80)

    class Meta:
        verbose_name = "zona"
        verbose_name_plural = "zonas"
        ordering = ["inventario", "nombre"]
        constraints = [
            models.UniqueConstraint(Lower("nombre"), "inventario", name="zona_nombre_unico_por_inventario"),
            # Destino de la referencia compuesta (zona_id, inventario_id) desde bien.
            models.UniqueConstraint(fields=["id", "inventario"], name="zona_id_inventario_unico"),
        ]

    def __str__(self):
        return self.nombre


class EstadoConservacion(models.TextChoices):
    NUEVO = "nuevo", "Nuevo"
    BUENO = "bueno", "Bueno"
    REGULAR = "regular", "Regular"
    MALO = "malo", "Malo"


class BienQuerySet(models.QuerySet):
    def actuales(self):
        return self.filter(retirado_en__isnull=True)


class Bien(models.Model):
    inventario = models.ForeignKey(Inventario, on_delete=models.CASCADE, related_name="bienes")
    zona = models.ForeignKey(Zona, on_delete=models.SET_NULL, null=True, blank=True, related_name="bienes")
    nombre = models.CharField(max_length=120)
    cantidad = models.PositiveIntegerField()
    estado_conservacion = models.CharField("estado de conservación", max_length=7, choices=EstadoConservacion.choices)
    valor_unitario = models.DecimalField("valor unitario (USD)", max_digits=14, decimal_places=2)
    atributos = models.JSONField(default=dict, blank=True)
    retirado_en = models.DateTimeField(null=True, blank=True)
    retirado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    objects = BienQuerySet.as_manager()

    class Meta:
        verbose_name = "bien"
        verbose_name_plural = "bienes"
        ordering = ["inventario", "nombre"]
        constraints = [
            models.CheckConstraint(condition=Q(cantidad__gt=0), name="bien_cantidad_positiva"),
            models.CheckConstraint(condition=Q(valor_unitario__gte=0), name="bien_valor_no_negativo"),
            models.CheckConstraint(
                condition=Q(estado_conservacion__in=EstadoConservacion.values), name="bien_estado_conservacion_valido"
            ),
            models.CheckConstraint(
                condition=Exact(
                    models.Func(F("atributos"), function="jsonb_typeof", output_field=models.CharField()),
                    Value("object"),
                ),
                name="bien_atributos_objeto",
            ),
            models.CheckConstraint(
                condition=(Q(retirado_en__isnull=True) & Q(retirado_por__isnull=True))
                | (Q(retirado_en__isnull=False) & Q(retirado_por__isnull=False)),
                name="bien_datos_de_retiro",
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def valor_total(self):
        return self.cantidad * self.valor_unitario


class Afecta(models.TextChoices):
    INMUEBLE = "inmueble", "Inmueble"
    BIEN = "bien", "Bien"


class Responsable(models.TextChoices):
    """Quién paga el daño: define si el pago es un ingreso (inquilino) o un egreso (propietario)."""

    INQUILINO = "inquilino", "Inquilino"
    PROPIETARIO = "propietario", "Propietario"


class EstadoIncidencia(models.TextChoices):
    ACTIVA = "activa", "Activa"
    ANULADA = "anulada", "Anulada"


class Incidencia(models.Model):
    propiedad = models.ForeignKey(Propiedad, on_delete=models.PROTECT, related_name="incidencias")
    titularidad = models.ForeignKey(Titularidad, on_delete=models.PROTECT, related_name="incidencias")
    fecha_ocurrencia = models.DateField("fecha de ocurrencia")
    descripcion = models.TextField("descripción")
    afecta = models.CharField(max_length=8, choices=Afecta.choices)
    # Un bien con incidencias no se borra: se marca como retirado (D-8).
    bien = models.ForeignKey(Bien, on_delete=models.PROTECT, null=True, blank=True, related_name="incidencias")
    # Lo asigna un trigger según la fecha de ocurrencia (RF-42, RF-46).
    version_contrato = models.ForeignKey(
        VersionContrato, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="incidencias"
    )
    responsable = models.CharField(max_length=11, choices=Responsable.choices, blank=True, default="")
    monto_danio = models.DecimalField("monto del daño (USD)", max_digits=14, decimal_places=2, null=True, blank=True)
    factura = models.FileField(upload_to="facturas/%Y/%m/", blank=True)
    estado = models.CharField(max_length=7, choices=EstadoIncidencia.choices, default=EstadoIncidencia.ACTIVA)
    motivo_anulacion = models.TextField(blank=True, default="")
    anulada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    anulada_en = models.DateTimeField(null=True, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "incidencia"
        verbose_name_plural = "incidencias"
        ordering = ["propiedad", "-fecha_ocurrencia"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(afecta=Afecta.INMUEBLE) & Q(bien__isnull=True)) | (Q(afecta=Afecta.BIEN) & Q(bien__isnull=False)),
                name="incidencia_afecta_coherente",
            ),
            models.CheckConstraint(
                condition=Q(monto_danio__isnull=True) | Q(monto_danio__gte=0), name="incidencia_monto_no_negativo"
            ),
            models.CheckConstraint(
                condition=(
                    Q(estado=EstadoIncidencia.ACTIVA)
                    & Q(motivo_anulacion="")
                    & Q(anulada_por__isnull=True)
                    & Q(anulada_en__isnull=True)
                )
                | (
                    Q(estado=EstadoIncidencia.ANULADA)
                    & ~Q(motivo_anulacion="")
                    & Q(anulada_por__isnull=False)
                    & Q(anulada_en__isnull=False)
                ),
                name="incidencia_datos_de_anulacion",
            ),
            models.CheckConstraint(
                condition=Q(responsable__in=["", *Responsable.values]), name="incidencia_responsable_valido"
            ),
            # Destino de la referencia compuesta (incidencia_id, propiedad_id) desde movimiento.
            models.UniqueConstraint(fields=["id", "propiedad"], name="incidencia_id_propiedad_unico"),
        ]

    def __str__(self):
        return f"{self.propiedad.codigo} · {self.fecha_ocurrencia} · {self.descripcion[:40]}"
