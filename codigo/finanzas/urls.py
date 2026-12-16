from django.urls import path

from . import views, views_comisiones

app_name = "finanzas"

urlpatterns = [
    path("", views.movimientos, name="movimientos"),
    path("comisiones/", views_comisiones.comisiones, name="comisiones"),
    path("comisiones/<int:contrato_id>/porcentaje/", views_comisiones.configurar_porcentaje, name="porcentaje"),
    path("comisiones/<int:contrato_id>/liquidar/", views_comisiones.liquidar, name="liquidar"),
    path("<str:codigo>/cerrar/", views_comisiones.cerrar, name="cerrar"),
    path("<str:codigo>/nuevo/", views.guardar, name="nuevo"),
    path("<str:codigo>/<int:movimiento_id>/", views.guardar, name="editar"),
    path("<str:codigo>/<int:movimiento_id>/eliminar/", views.eliminar, name="eliminar"),
    path("<str:codigo>/<int:movimiento_id>/comprobante/", views.comprobante, name="comprobante"),
]
