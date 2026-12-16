from django.urls import path

from . import views

app_name = "propiedades"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nueva/", views.nueva, name="nueva"),
    path("<str:codigo>/", views.ficha, name="ficha"),
]
