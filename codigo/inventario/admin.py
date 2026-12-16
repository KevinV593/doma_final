from django.contrib import admin

from .models import Bien, Incidencia, Inventario, Zona


@admin.register(Inventario)
class InventarioAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "estado", "actualizado_en")
    list_filter = ("estado",)


@admin.register(Zona)
class ZonaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "inventario")


@admin.register(Bien)
class BienAdmin(admin.ModelAdmin):
    list_display = ("nombre", "inventario", "zona", "cantidad", "estado_conservacion", "valor_unitario", "retirado_en")
    list_filter = ("estado_conservacion",)


@admin.register(Incidencia)
class IncidenciaAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "fecha_ocurrencia", "afecta", "bien", "version_contrato", "estado")
    list_filter = ("estado", "afecta")
    readonly_fields = ("version_contrato",)
