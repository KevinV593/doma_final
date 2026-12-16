"""Operaciones de propiedades que tocan varias tablas en una sola transacción."""
from django.db import transaction
from django.utils import timezone

from inventario.models import Inventario

from .models import Titularidad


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
