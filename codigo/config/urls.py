"""Rutas del sistema."""
from django.contrib import admin
from django.urls import include, path

from usuarios.views import inicio

urlpatterns = [
    path("", inicio, name="inicio"),
    path("", include("usuarios.urls")),
    path("propiedades/<str:codigo>/inventario/", include("inventario.urls")),
    path("propiedades/<str:codigo>/contratos/", include("contratos.urls")),
    path("propiedades/<str:codigo>/incidencias/", include("inventario.urls_incidencias")),
    path("propiedades/", include("propiedades.urls")),
    path("movimientos/", include("finanzas.urls")),
    path("propietarios/", include("usuarios.urls_propietarios")),
    path("admin/", admin.site.urls),
]
