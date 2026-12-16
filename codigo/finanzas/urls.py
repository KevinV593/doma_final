from django.urls import path

from . import views

app_name = "finanzas"

urlpatterns = [
    path("", views.movimientos, name="movimientos"),
    path("<str:codigo>/nuevo/", views.guardar, name="nuevo"),
    path("<str:codigo>/<int:movimiento_id>/", views.guardar, name="editar"),
    path("<str:codigo>/<int:movimiento_id>/eliminar/", views.eliminar, name="eliminar"),
    path("<str:codigo>/<int:movimiento_id>/comprobante/", views.comprobante, name="comprobante"),
]
