from django.urls import path

from . import views

app_name = "inventario"

urlpatterns = [
    path("", views.ver, name="ver"),
    path("zonas/", views.guardar_zona, name="nueva_zona"),
    path("zonas/<int:zona_id>/", views.guardar_zona, name="renombrar_zona"),
    path("zonas/<int:zona_id>/eliminar/", views.eliminar_zona, name="eliminar_zona"),
    path("bienes/", views.guardar_bien_vista, name="nuevo_bien"),
    path("bienes/<int:bien_id>/", views.guardar_bien_vista, name="editar_bien"),
    path("bienes/<int:bien_id>/retirar/", views.retirar, name="retirar_bien"),
    path("bienes/<int:bien_id>/fotografia/", views.fotografia, name="fotografia_bien"),
    path("sin-bienes/", views.sin_bienes, name="sin_bienes"),
    path("eliminar/", views.eliminar_registro, name="eliminar_registro"),
]
