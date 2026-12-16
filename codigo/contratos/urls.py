from django.urls import path

from . import views

app_name = "contratos"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nuevo/", views.registrar, name="registrar"),
    path("<int:contrato_id>/version/", views.nueva_version, name="nueva_version"),
    path("<int:contrato_id>/terminar/", views.terminar, name="terminar"),
    path("<int:contrato_id>/versiones/<int:numero>/pdf/", views.descargar_pdf, name="pdf"),
]
