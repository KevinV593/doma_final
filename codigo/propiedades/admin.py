from django.contrib import admin

from .models import Propiedad, Titularidad


class TitularidadEnLinea(admin.TabularInline):
    model = Titularidad
    extra = 0
    fields = ("propietario", "inicio", "fin", "fecha_efectiva")


@admin.register(Propiedad)
class PropiedadAdmin(admin.ModelAdmin):
    list_display = ("codigo", "tipo", "direccion", "identificador_unidad", "estado")
    list_filter = ("tipo", "estado")
    search_fields = ("codigo", "direccion")
    readonly_fields = ("codigo", "registrado_en")
    inlines = [TitularidadEnLinea]


@admin.register(Titularidad)
class TitularidadAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "propietario", "fecha_efectiva", "fin")
    list_filter = ("fin",)
