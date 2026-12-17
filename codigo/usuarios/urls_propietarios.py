from django.urls import path

from . import views_propietarios as views

app_name = "propietarios"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nuevo/", views.nuevo, name="nuevo"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/clave/", views.clave, name="clave"),
    path("<int:pk>/activar/", views.activar, name="activar"),
    path("<int:pk>/desactivar/", views.desactivar, name="desactivar"),
]
