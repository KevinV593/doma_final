"""Pruebas de ficha, edición, eliminación y baja de propiedades (RF-10 a RF-13)."""
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, momento
from inventario.models import Zona
from propiedades.models import EstadoPropiedad, Propiedad, Titularidad
from usuarios.models import Rol

DATOS_EDICION = {
    "direccion": "  Calle Nueva   123 ",
    "es_unidad": "on",
    "identificador_unidad": "7C",
    "superficie_m2": "120",
    "valor_adquisicion": "150000",
    "anio_adquisicion": "2019",
}


def url(nombre, propiedad):
    return reverse(f"propiedades:{nombre}", args=[propiedad.codigo])


class FichaTests(PruebaBase):
    def test_muestra_datos_e_historial_de_titularidad(self):
        prop = crear_propiedad(self.admin, self.duenio)
        nuevo = crear_usuario(Rol.PROPIETARIO)
        cambiar_titular(prop, nuevo, self.admin, momento(2026, 6, 1))
        self.client.force_login(nuevo)
        r = self.client.get(url("ficha", prop))
        self.assertContains(r, "Historial de titularidad")
        self.assertContains(r, self.duenio.cedula)
        self.assertContains(r, "Anterior")
        self.assertContains(r, "Vigente")
        self.assertContains(r, "Dar de baja")  # tiene titularidades anteriores: no se puede eliminar

    def test_propiedad_nueva_ofrece_eliminar(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)
        r = self.client.get(url("ficha", prop))
        self.assertContains(r, 'id="ventana-eliminar"')
        self.assertNotContains(r, 'id="ventana-baja"')


class EditarTests(PruebaBase):
    def test_titular_edita_con_las_validaciones_del_alta(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)
        r = self.client.post(url("editar", prop), {**DATOS_EDICION, "superficie_m2": "0"})
        self.assertContains(r, "La superficie debe ser mayor que cero.")
        r = self.client.post(url("editar", prop), {**DATOS_EDICION, "tipo": "casa"})
        self.assertRedirects(r, url("ficha", prop), fetch_redirect_response=False)
        prop.refresh_from_db()
        self.assertEqual(prop.direccion, "Calle Nueva 123")
        self.assertEqual(prop.identificador_unidad, "7C")
        self.assertEqual(prop.anio_adquisicion, 2019)
        self.assertEqual(prop.tipo, "departamento")  # el tipo queda fijo (D-17)

    def test_quitar_unidad_borra_el_identificador(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.admin)
        datos = {k: v for k, v in DATOS_EDICION.items() if k != "es_unidad"}
        self.client.post(url("editar", prop), datos)
        prop.refresh_from_db()
        self.assertFalse(prop.es_unidad)
        self.assertEqual(prop.identificador_unidad, "")

    def test_otro_propietario_o_contador_no_editan(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(crear_usuario(Rol.PROPIETARIO))
        self.assertEqual(self.client.post(url("editar", prop), DATOS_EDICION).status_code, 404)
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.post(url("editar", prop), DATOS_EDICION).status_code, 403)

    def test_titular_anterior_no_edita(self):
        prop = crear_propiedad(self.admin, self.duenio)
        cambiar_titular(prop, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 6, 1))
        self.client.force_login(self.duenio)
        self.assertEqual(self.client.post(url("editar", prop), DATOS_EDICION).status_code, 404)


class EliminarTests(PruebaBase):
    def test_elimina_si_solo_tiene_datos_de_alta(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)
        r = self.client.post(url("eliminar", prop))
        self.assertRedirects(r, reverse("propiedades:listado"), fetch_redirect_response=False)
        self.assertFalse(Propiedad.objects.exists())
        self.assertFalse(Titularidad.objects.exists())

    def test_no_elimina_con_inventario_registrado(self):
        prop = crear_propiedad(self.admin, self.duenio)
        Zona.objects.create(inventario=prop.inventario, nombre="Sala")
        self.client.force_login(self.admin)
        self.client.post(url("eliminar", prop))
        self.assertTrue(Propiedad.objects.filter(pk=prop.pk).exists())

    def test_eliminar_exige_post(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url("eliminar", prop)).status_code, 405)


class BajaTests(PruebaBase):
    def test_contrato_vigente_impide_la_baja(self):
        prop = crear_propiedad(self.admin, self.duenio)
        crear_contrato(prop, self.admin, inicio=timezone.localdate() - timedelta(days=10))
        self.client.force_login(self.admin)
        r = self.client.get(url("ficha", prop))
        self.assertContains(r, "tiene un contrato vigente")
        self.client.post(url("baja", prop))
        prop.refresh_from_db()
        self.assertEqual(prop.estado, EstadoPropiedad.ACTIVA)

    def test_baja_conserva_historial_y_sale_del_listado(self):
        prop = crear_propiedad(self.admin, self.duenio)
        crear_contrato(prop, self.admin, inicio=date(2025, 1, 1), fin=date(2025, 12, 31))
        self.client.force_login(self.duenio)
        r = self.client.post(url("baja", prop))
        self.assertRedirects(r, reverse("propiedades:listado"), fetch_redirect_response=False)
        prop.refresh_from_db()
        self.assertEqual(prop.estado, EstadoPropiedad.BAJA)
        self.assertEqual(prop.baja_por, self.duenio)
        self.assertContains(self.client.get(reverse("propiedades:listado")), "se dio de baja")
        self.assertNotContains(self.client.get(reverse("propiedades:listado")), prop.codigo)
        r = self.client.get(reverse("propiedades:listado") + "?bajas=1")
        self.assertContains(r, prop.codigo)
        r = self.client.get(url("ficha", prop))
        self.assertContains(r, "Dada de baja")
        self.assertNotContains(r, 'id="ventana-editar"')
        self.assertEqual(self.client.post(url("editar", prop), DATOS_EDICION).status_code, 403)

    def test_sin_historial_no_se_da_de_baja(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.admin)
        self.client.post(url("baja", prop))
        prop.refresh_from_db()
        self.assertEqual(prop.estado, EstadoPropiedad.ACTIVA)


class EdicionValoresInicialesTests(PruebaBase):
    def test_decimales_con_punto_para_el_campo_numerico(self):
        prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.admin)
        r = self.client.get(url("editar", prop))
        self.assertContains(r, 'value="95000.00"')
        self.assertContains(r, 'value="85.50"')
