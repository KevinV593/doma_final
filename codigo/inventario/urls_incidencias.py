from django.urls import path

from . import views_incidencias as views

app_name = "incidencias"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nueva/", views.guardar, name="nueva"),
    path("<int:incidencia_id>/", views.guardar, name="editar"),
    path("<int:incidencia_id>/anular/", views.anular, name="anular"),
    path("<int:incidencia_id>/factura/", views.factura, name="factura"),
]
