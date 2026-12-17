"""Rutas del sistema."""
from django.contrib import admin
from django.urls import include, path

from contratos.views_resumen import resumen as contratos_resumen
from inventario.views_resumen import resumen as inventario_resumen
from usuarios.views import inicio

urlpatterns = [
    path("", inicio, name="inicio"),
    path("", include("usuarios.urls")),
    path("propiedades/<str:codigo>/inventario/", include("inventario.urls")),
    path("propiedades/<str:codigo>/contratos/", include("contratos.urls")),
    path("propiedades/<str:codigo>/incidencias/", include("inventario.urls_incidencias")),
    path("propiedades/", include("propiedades.urls")),
    path("contratos/", contratos_resumen, name="contratos_resumen"),
    path("inventarios/", inventario_resumen, name="inventario_resumen"),
    path("movimientos/", include("finanzas.urls")),
    path("propietarios/", include("usuarios.urls_propietarios")),
    path("admin/", admin.site.urls),
]
