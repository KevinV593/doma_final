"""Rutas. Por ahora solo el panel de administración para revisar los datos."""
from django.contrib import admin
from django.urls import path

urlpatterns = [
    path("admin/", admin.site.urls),
]
