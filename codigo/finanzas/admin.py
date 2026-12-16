from django.contrib import admin

from .models import LiquidacionComision, Movimiento, Periodo


@admin.register(Periodo)
class PeriodoAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "mes", "cerrado_en", "ingresos_brutos", "egresos_operativos", "comisiones", "utilidad_neta")
    list_filter = ("mes",)


@admin.register(Movimiento)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ("propiedad", "fecha", "tipo", "es_cobro_alquiler", "concepto", "monto", "periodo")
    list_filter = ("tipo", "es_cobro_alquiler")
    readonly_fields = ("periodo",)


@admin.register(LiquidacionComision)
class LiquidacionAdmin(admin.ModelAdmin):
    list_display = ("periodo", "contrato", "base", "porcentaje", "comision", "estado")
    list_filter = ("estado",)
