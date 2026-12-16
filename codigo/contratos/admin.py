from django.contrib import admin

from .models import AdministradorExterno, Contrato, Inquilino, VersionContrato


@admin.register(Inquilino, AdministradorExterno)
class ContraparteAdmin(admin.ModelAdmin):
    list_display = ("nombre", "nombre_normalizado")
    search_fields = ("nombre",)


class VersionEnLinea(admin.TabularInline):
    model = VersionContrato
    extra = 0
    fields = ("numero", "fecha_efectiva", "fecha_fin", "documento", "entrega", "inventario_pendiente")


@admin.register(Contrato)
class ContratoAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "modalidad", "tipo_contraparte", "fecha_inicio", "fecha_fin", "porcentaje_comision")
    list_filter = ("modalidad", "tipo_contraparte")
    inlines = [VersionEnLinea]
