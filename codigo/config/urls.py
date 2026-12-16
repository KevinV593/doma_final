"""Rutas del sistema."""
from django.contrib import admin
from django.urls import include, path

from usuarios.views import inicio

urlpatterns = [
    path("", inicio, name="inicio"),
    path("", include("usuarios.urls")),
    path("propiedades/<str:codigo>/inventario/", include("inventario.urls")),
    path("propiedades/<str:codigo>/contratos/", include("contratos.urls")),
    path("propiedades/", include("propiedades.urls")),
    path("admin/", admin.site.urls),
]
