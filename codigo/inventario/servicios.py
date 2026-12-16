"""Operaciones del inventario actual de una propiedad (RF-19 a RF-29)."""
from django.db import transaction
from django.utils import timezone

from propiedades.models import TipoPropiedad

from .models import Bien, EstadoInventario

# Sugerencias de zonas por tipo de propiedad (RF-22). Catálogo fijo de la aplicación.
SUGERENCIAS_ZONAS = {
    TipoPropiedad.CASA: ["Sala", "Comedor", "Cocina", "Dormitorio", "Patio", "Garaje", "Lavandería"],
    TipoPropiedad.DEPARTAMENTO: ["Sala", "Comedor", "Cocina", "Dormitorio", "Baño", "Balcón"],
    TipoPropiedad.LOCAL_COMERCIAL: ["Atención al cliente", "Exhibición", "Caja", "Bodega", "Oficina", "Área de trabajo"],
}


def _quitar_bien(bien, usuario, ahora):
    """Un bien con incidencias se marca como retirado para conservar el historial; si no, se borra (D-8)."""
    if bien.incidencias.exists():
        bien.retirado_en = ahora
        bien.retirado_por = usuario
        bien.zona = None
        bien.save(update_fields=["retirado_en", "retirado_por", "zona"])
    else:
        bien.delete()


@transaction.atomic
def guardar_bien(bien, usuario):
    """Alta o edición de un bien. Con el primer bien el estado pasa a «Con bienes» (RF-23)."""
    bien.save()
    inventario = bien.inventario
    if inventario.estado != EstadoInventario.CON_BIENES:
        inventario.estado = EstadoInventario.CON_BIENES
        inventario.save(update_fields=["estado", "actualizado_en"])
    return bien


@transaction.atomic
def retirar_bien(bien, usuario, sin_bienes=False):
    """Retira un bien del inventario actual. Si era el último, vuelve a «Pendiente de revisión»
    salvo que el usuario confirme que la propiedad queda sin bienes (RF-28)."""
    inventario = bien.inventario
    _quitar_bien(bien, usuario, timezone.now())
    if not Bien.objects.actuales().filter(inventario=inventario).exists():
        inventario.estado = EstadoInventario.SIN_BIENES if sin_bienes else EstadoInventario.PENDIENTE_REVISION
        inventario.save(update_fields=["estado", "actualizado_en"])


def confirmar_sin_bienes(inventario):
    """«Confirmar que está sin bienes» (RF-21). Solo si no hay bienes actuales."""
    if Bien.objects.actuales().filter(inventario=inventario).exists():
        raise ValueError("El inventario tiene bienes registrados.")
    inventario.estado = EstadoInventario.SIN_BIENES
    inventario.save(update_fields=["estado", "actualizado_en"])


@transaction.atomic
def eliminar_registro_actual(inventario, usuario):
    """Retira zonas y bienes actuales y vuelve a «Pendiente de revisión» (RF-29).
    Los bienes ligados a incidencias se conservan como retirados (D-8)."""
    ahora = timezone.now()
    for bien in Bien.objects.actuales().filter(inventario=inventario):
        _quitar_bien(bien, usuario, ahora)
    inventario.zonas.all().delete()
    inventario.estado = EstadoInventario.PENDIENTE_REVISION
    inventario.save(update_fields=["estado", "actualizado_en"])
