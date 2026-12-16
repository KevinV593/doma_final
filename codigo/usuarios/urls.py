from django.urls import path

from . import views

app_name = "usuarios"

urlpatterns = [
    path("iniciar-sesion/", views.IniciarSesionView.as_view(), name="iniciar_sesion"),
    path("registrar/", views.registrar, name="registrar"),
    path("cerrar-sesion/", views.CerrarSesionView.as_view(), name="cerrar_sesion"),
]
