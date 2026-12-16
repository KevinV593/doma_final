"""Pruebas del cambio de titularidad (RF-14, RF-15, RF-16, RF-30)."""
from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, crear_propiedad, crear_usuario
from propiedades.models import Titularidad
from usuarios.models import Rol


class CambioTitularidadTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.nuevo = crear_usuario(Rol.PROPIETARIO)
        self.url = reverse("propiedades:cambiar_titular", args=[self.prop.codigo])

    def test_solo_el_administrador(self):
        self.client.force_login(self.duenio)
        self.assertEqual(self.client.post(self.url, {"titular": self.nuevo.pk}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("propiedades:ficha", args=[self.prop.codigo])), "Cambiar titular")

    def test_revisar_muestra_saliente_y_entrante_sin_guardar(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url, {"titular": self.nuevo.pk, "paso": "revisar"})
        self.assertContains(r, "Titular saliente")
        self.assertContains(r, self.nuevo.cedula)
        self.assertContains(r, "inmediato")
        self.assertEqual(self.prop.titularidad_vigente.propietario, self.duenio)

    def test_entrante_distinto_activo_y_propietario(self):
        self.client.force_login(self.admin)
        inactivo = crear_usuario(Rol.PROPIETARIO)
        inactivo.is_active = False
        inactivo.save()
        for usuario in (self.duenio, inactivo, crear_usuario(Rol.CONTADOR)):
            r = self.client.post(self.url, {"titular": usuario.pk, "paso": "confirmar"})
            self.assertContains(r, "Selecciona un propietario válido.")
        self.assertEqual(Titularidad.objects.filter(propiedad=self.prop).count(), 1)

    def test_confirmar_cambia_en_una_operacion_con_fecha_de_hoy(self):
        codigo = self.prop.codigo
        self.client.force_login(self.admin)
        r = self.client.post(self.url, {"titular": self.nuevo.pk, "paso": "confirmar"})
        self.assertRedirects(r, reverse("propiedades:ficha", args=[codigo]) + "?pestana=titularidad", fetch_redirect_response=False)
        saliente, entrante = Titularidad.objects.filter(propiedad=self.prop).order_by("inicio")
        self.assertIsNotNone(saliente.fin)
        self.assertEqual(saliente.fin, entrante.inicio)
        self.assertEqual(entrante.propietario, self.nuevo)
        self.assertEqual(entrante.fecha_efectiva, timezone.localdate())
        self.assertEqual(entrante.registrado_por, self.admin)
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.codigo, codigo)

    def test_listados_se_actualizan(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {"titular": self.nuevo.pk, "paso": "confirmar"})
        listado = reverse("propiedades:listado")
        self.client.force_login(self.nuevo)
        self.assertContains(self.client.get(listado), self.prop.codigo)
        self.client.force_login(self.duenio)
        self.assertNotContains(self.client.get(listado), self.prop.codigo)
        self.assertEqual(self.client.get(reverse("propiedades:ficha", args=[self.prop.codigo])).status_code, 404)
