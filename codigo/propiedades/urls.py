from django.urls import path

from . import views

app_name = "propiedades"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nueva/", views.nueva, name="nueva"),
    path("<str:codigo>/", views.ficha, name="ficha"),
    path("<str:codigo>/editar/", views.editar, name="editar"),
    path("<str:codigo>/eliminar/", views.eliminar, name="eliminar"),
    path("<str:codigo>/baja/", views.baja, name="baja"),
    path("<str:codigo>/titular/", views.cambiar_titular, name="cambiar_titular"),
]
