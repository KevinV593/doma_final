"""Pruebas del alta de propiedades (RF-01 a RF-08, RF-21)."""
from django.urls import reverse

from comun.pruebas import PruebaBase, crear_usuario
from inventario.models import EstadoInventario
from propiedades.models import Propiedad
from usuarios.models import Rol

DATOS = {
    "tipo": "departamento",
    "direccion": "  Av. Amazonas   N24-56 ",
    "es_unidad": "on",
    "identificador_unidad": " 4B ",
    "superficie_m2": "85.50",
    "valor_adquisicion": "95000",
    "anio_adquisicion": "2020",
}


class AltaPropiedadTests(PruebaBase):
    url = reverse("propiedades:nueva")

    def test_propietario_queda_como_titular(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, DATOS)
        propiedad = Propiedad.objects.get()
        self.assertRedirects(r, reverse("propiedades:ficha", args=[propiedad.codigo]), fetch_redirect_response=False)
        self.assertRegex(propiedad.codigo, r"^DEP-\d{3,}$")
        self.assertEqual(propiedad.direccion, "Av. Amazonas N24-56")
        self.assertEqual(propiedad.identificador_unidad, "4B")
        self.assertEqual(propiedad.titularidad_vigente.propietario, self.duenio)
        self.assertEqual(propiedad.registrado_por, self.duenio)
        self.assertEqual(propiedad.inventario.estado, EstadoInventario.PENDIENTE_REVISION)

    def test_propietario_no_puede_elegir_otro_titular(self):
        otro = crear_usuario(Rol.PROPIETARIO)
        self.client.force_login(self.duenio)
        self.client.post(self.url, {**DATOS, "titular": otro.pk})
        self.assertEqual(Propiedad.objects.get().titularidad_vigente.propietario, self.duenio)

    def test_administrador_debe_elegir_un_propietario_activo(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url, DATOS)
        self.assertContains(r, "Selecciona al titular de la propiedad.")
        inactivo = crear_usuario(Rol.PROPIETARIO)
        inactivo.is_active = False
        inactivo.save()
        contador = crear_usuario(Rol.CONTADOR)
        for usuario in (inactivo, contador):
            r = self.client.post(self.url, {**DATOS, "titular": usuario.pk})
            self.assertEqual(r.status_code, 200)
        self.assertFalse(Propiedad.objects.exists())
        self.client.post(self.url, {**DATOS, "titular": self.duenio.pk})
        propiedad = Propiedad.objects.get()
        self.assertEqual(propiedad.titularidad_vigente.propietario, self.duenio)
        self.assertEqual(propiedad.registrado_por, self.admin)

    def test_identificador_solo_si_es_unidad(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, {**DATOS, "identificador_unidad": ""})
        self.assertContains(r, "Indica el número o identificador de la unidad")
        datos = {k: v for k, v in DATOS.items() if k != "es_unidad"}
        self.client.post(self.url, {**datos, "tipo": "casa"})
        self.assertEqual(Propiedad.objects.get().identificador_unidad, "")

    def test_validaciones_de_superficie_valor_y_anio(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, {**DATOS, "superficie_m2": "0", "valor_adquisicion": "-1", "anio_adquisicion": "3000"})
        self.assertContains(r, "La superficie debe ser mayor que cero.")
        self.assertContains(r, "El valor no puede ser negativo.")
        self.assertContains(r, "no puede ser posterior a")
        self.assertFalse(Propiedad.objects.exists())

    def test_confirmacion_se_muestra_una_sola_vez(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, DATOS, follow=True)
        self.assertContains(r, "Titular registrado")
        self.assertContains(r, "Registrar inventario")
        r = self.client.get(r.request["PATH_INFO"])
        self.assertNotContains(r, "Titular registrado")

    def test_contador_no_registra(self):
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.get(self.url).status_code, 403)


class VentanaNuevaPropiedadTests(PruebaBase):
    """La ventana de alta se abre sobre el listado y muestra un resumen antes de guardar (maqueta PANT-02 · 2 y 2B)."""

    url = reverse("propiedades:nueva")

    def test_listado_incluye_la_ventana_de_alta(self):
        self.client.force_login(self.duenio)
        r = self.client.get(reverse("propiedades:listado"))
        self.assertContains(r, 'id="ventana-nueva"')
        self.assertContains(r, "Titular: ")
        self.assertNotContains(r, 'id="ventana-confirmar"')

    def test_get_abre_la_ventana_sobre_el_listado(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url)
        self.assertTemplateUsed(r, "propiedades/listado.html")
        self.assertContains(r, "Propietario registrado")

    def test_revisar_muestra_resumen_sin_guardar(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.url, {**DATOS, "titular": self.duenio.pk, "paso": "revisar"})
        self.assertContains(r, "Confirmar nueva propiedad")
        self.assertContains(r, self.duenio.cedula)
        self.assertContains(r, "Estado: Libre")
        self.assertContains(r, "USD 95")
        self.assertFalse(Propiedad.objects.exists())

    def test_revisar_con_errores_vuelve_al_formulario(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, {**DATOS, "superficie_m2": "0", "paso": "revisar"})
        self.assertContains(r, "La superficie debe ser mayor que cero.")
        self.assertNotContains(r, 'id="ventana-confirmar"')

    def test_confirmar_y_guardar(self):
        self.client.force_login(self.duenio)
        r = self.client.post(self.url, {**DATOS, "paso": "guardar"})
        propiedad = Propiedad.objects.get()
        self.assertRedirects(r, reverse("propiedades:ficha", args=[propiedad.codigo]), fetch_redirect_response=False)
