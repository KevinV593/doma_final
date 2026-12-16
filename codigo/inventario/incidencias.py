"""Registro, edición y anulación de incidencias (RF-41 a RF-47)."""
from django.db import transaction
from django.utils import timezone

from comun.archivos import leer_adjunto

from .models import EstadoIncidencia


def guardar_incidencia(form, adjunto, usuario):
    """Alta o edición. La versión contractual la asigna PostgreSQL según la fecha (RF-42, RF-46)."""
    with transaction.atomic():
        incidencia = form.save(commit=False)
        if not incidencia.pk:
            incidencia.titularidad = form.propiedad.titularidad_vigente
            incidencia.registrado_por = usuario
        if adjunto:
            incidencia.factura.save(adjunto["nombre"], leer_adjunto(adjunto), save=False)
        incidencia.save()
    incidencia.refresh_from_db(fields=["version_contrato"])
    return incidencia


def anular_incidencia(incidencia, motivo, usuario):
    """Queda «Anulada» con quién y cuándo; se conservan sus datos y vínculos (RF-47)."""
    incidencia.estado = EstadoIncidencia.ANULADA
    incidencia.motivo_anulacion = motivo
    incidencia.anulada_por = usuario
    incidencia.anulada_en = timezone.now()
    incidencia.save(update_fields=["estado", "motivo_anulacion", "anulada_por", "anulada_en"])
    return incidencia
