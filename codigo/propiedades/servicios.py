"""Operaciones de propiedades que tocan varias tablas en una sola transacción."""
from django.db import transaction
from django.utils import timezone

from inventario.models import Inventario

from .models import EstadoPropiedad, Titularidad


@transaction.atomic
def registrar_propiedad(propiedad, titular, registrado_por):
    """Alta + titularidad inicial + inventario «Pendiente de revisión» en una operación (RF-06, RF-07, RF-21)."""
    propiedad.registrado_por = registrado_por
    propiedad.save()
    propiedad.refresh_from_db(fields=["codigo"])  # el trigger asigna el código (RF-05)
    ahora = timezone.now()
    Titularidad.objects.create(
        propiedad=propiedad,
        propietario=titular,
        inicio=ahora,
        fecha_efectiva=timezone.localdate(ahora),
        registrado_por=registrado_por,
    )
    Inventario.objects.create(propiedad=propiedad)
    return propiedad


@transaction.atomic
def eliminar_propiedad(propiedad):
    """Borra una propiedad registrada por error junto con su titularidad inicial e inventario vacío (RF-12)."""
    propiedad.delete()


def dar_de_baja(propiedad, usuario):
    """La propiedad deja de estar activa y se conserva su historial (RF-13)."""
    propiedad.estado = EstadoPropiedad.BAJA
    propiedad.fecha_baja = timezone.now()
    propiedad.baja_por = usuario
    propiedad.save(update_fields=["estado", "fecha_baja", "baja_por"])


@transaction.atomic
def cambiar_titularidad(propiedad, entrante, registrado_por):
    """Cierra la titularidad saliente e inicia la entrante en una sola operación, con efecto inmediato.
    La fecha efectiva es el día de la confirmación (RF-15, RF-30). El código y el inventario se conservan (RF-17)."""
    saliente = Titularidad.objects.select_for_update().get(propiedad=propiedad, fin__isnull=True)
    if saliente.propietario_id == entrante.pk:
        raise ValueError("El titular entrante debe ser distinto del saliente.")
    ahora = timezone.now()
    saliente.fin = ahora
    saliente.save(update_fields=["fin"])
    return Titularidad.objects.create(
        propiedad=propiedad,
        propietario=entrante,
        inicio=ahora,
        fecha_efectiva=timezone.localdate(ahora),
        registrado_por=registrado_por,
    )
