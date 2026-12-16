"""Pruebas de la pantalla de inventario (RF-19 a RF-29)."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from comun.pruebas import PruebaBase, cambiar_titular, crear_propiedad, crear_usuario, momento
from inventario.models import Afecta, Bien, EstadoConservacion, EstadoInventario, Incidencia, Zona
from propiedades.servicios import dar_de_baja
from usuarios.models import Rol

BIEN = {"nombre": " Sofá  cama ", "zona": "", "cantidad": "2", "estado_conservacion": "bueno", "valor_unitario": "150.50"}


class InventarioVistaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.inv = self.prop.inventario
        self.client.force_login(self.duenio)

    def u(self, nombre, *args):
        return reverse(f"inventario:{nombre}", args=[self.prop.codigo, *args])

    def test_consulta_muestra_estado_y_sugerencias_por_tipo(self):
        r = self.client.get(self.u("ver"))
        self.assertContains(r, "Pendiente de revisión")
        self.assertContains(r, "Confirmar que está sin bienes")
        for zona in ("Sala", "Comedor", "Cocina", "Dormitorio", "Baño", "Balcón"):
            self.assertContains(r, f'data-sugerencia="{zona}"')
        self.assertNotContains(r, 'data-sugerencia="Garaje"')

    def test_zonas_crear_repetida_renombrar_y_eliminar(self):
        self.client.post(self.u("nueva_zona"), {"nombre": " Dormitorio  principal "})
        zona = Zona.objects.get()
        self.assertEqual(zona.nombre, "Dormitorio principal")
        r = self.client.post(self.u("nueva_zona"), {"nombre": "dormitorio PRINCIPAL"})
        self.assertContains(r, "Ya existe una zona con ese nombre")
        bien = Bien.objects.create(inventario=self.inv, zona=zona, nombre="Cama", cantidad=1,
                                   estado_conservacion="bueno", valor_unitario=Decimal("400"))
        self.client.post(self.u("renombrar_zona", zona.pk), {"nombre": "Habitación"})
        bien.refresh_from_db()
        self.assertEqual(bien.zona.nombre, "Habitación")
        self.client.post(self.u("eliminar_zona", zona.pk))
        bien.refresh_from_db()
        self.assertIsNone(bien.zona)
        self.assertEqual(bien.valor_total, Decimal("400"))

    def test_agregar_bien_con_atributos_pasa_a_con_bienes(self):
        zona = Zona.objects.create(inventario=self.inv, nombre="Sala")
        datos = {**BIEN, "zona": zona.pk, "atributo_nombre": ["Material", "", "Color"], "atributo_valor": ["madera", "", "gris"]}
        self.client.post(self.u("nuevo_bien"), datos)
        bien = Bien.objects.get()
        self.assertEqual(bien.nombre, "Sofá cama")
        self.assertEqual(bien.atributos, {"Material": "madera", "Color": "gris"})
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.CON_BIENES)
        r = self.client.get(self.u("ver"))
        self.assertContains(r, "USD 301")  # 2 × 150,50
        self.assertContains(r, "Material: madera")

    def test_validaciones_del_bien(self):
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "cantidad": "0", "valor_unitario": "-1"})
        self.assertContains(r, "La cantidad debe ser un número entero mayor que cero.")
        self.assertContains(r, "El valor no puede ser negativo.")
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "atributo_nombre": ["Material"], "atributo_valor": [""]})
        self.assertContains(r, "Cada atributo necesita nombre y valor.")
        otra = crear_propiedad(self.admin, self.duenio)
        zona_ajena = Zona.objects.create(inventario=otra.inventario, nombre="Sala")
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "zona": zona_ajena.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Bien.objects.exists())

    def test_editar_bien_y_quitar_atributos(self):
        bien = Bien.objects.create(inventario=self.inv, nombre="Mesa", cantidad=1, estado_conservacion="bueno",
                                   valor_unitario=Decimal("80"), atributos={"Material": "pino"})
        r = self.client.get(self.u("ver") + f"?editar_bien={bien.pk}")
        self.assertContains(r, 'value="pino"')
        self.client.post(self.u("editar_bien", bien.pk), {**BIEN, "nombre": "Mesa grande", "cantidad": "3"})
        bien.refresh_from_db()
        self.assertEqual((bien.nombre, bien.cantidad, bien.atributos), ("Mesa grande", 3, {}))

    def test_retirar_ultimo_bien_vuelve_a_pendiente_o_sin_bienes(self):
        b1 = Bien.objects.create(inventario=self.inv, nombre="Mesa", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        self.inv.estado = EstadoInventario.CON_BIENES
        self.inv.save()
        self.client.post(self.u("retirar_bien", b1.pk))
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.PENDIENTE_REVISION)
        self.assertFalse(Bien.objects.exists())
        b2 = Bien.objects.create(inventario=self.inv, nombre="Silla", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        self.client.post(self.u("retirar_bien", b2.pk), {"sin_bienes": "on"})
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.SIN_BIENES)

    def test_bien_con_incidencia_se_conserva_como_retirado(self):
        bien = Bien.objects.create(inventario=self.inv, nombre="Refrigeradora", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        Incidencia.objects.create(propiedad=self.prop, titularidad=self.prop.titularidad_vigente, fecha_ocurrencia=date(2026, 3, 1),
                                  descripcion="Golpe", afecta=Afecta.BIEN, bien=bien, registrado_por=self.duenio)
        self.client.post(self.u("eliminar_registro"))
        bien.refresh_from_db()
        self.assertIsNotNone(bien.retirado_en)
        self.assertNotContains(self.client.get(self.u("ver")), "Refrigeradora")

    def test_confirmar_sin_bienes_y_eliminar_registro(self):
        self.client.post(self.u("sin_bienes"))
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.SIN_BIENES)
        Zona.objects.create(inventario=self.inv, nombre="Sala")
        Bien.objects.create(inventario=self.inv, nombre="Mesa", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        self.client.post(self.u("eliminar_registro"))
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.PENDIENTE_REVISION)
        self.assertFalse(Zona.objects.exists() or Bien.objects.exists())

    def test_sin_bienes_rechazado_si_hay_bienes(self):
        Bien.objects.create(inventario=self.inv, nombre="Mesa", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        self.client.post(self.u("sin_bienes"))
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.estado, EstadoInventario.PENDIENTE_REVISION)

    def test_permisos(self):
        self.client.force_login(crear_usuario(Rol.PROPIETARIO))
        self.assertEqual(self.client.get(self.u("ver")).status_code, 404)
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.get(self.u("ver")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.u("nueva_zona"), {"nombre": "Sala"}).status_code, 302)
        nuevo = crear_usuario(Rol.PROPIETARIO)
        cambiar_titular(self.prop, nuevo, self.admin, momento(2026, 6, 1))
        self.client.force_login(nuevo)  # el inventario sigue con la propiedad (RF-17)
        self.assertContains(self.client.get(self.u("ver")), "Sala")

    def test_baja_solo_consulta(self):
        dar_de_baja(self.prop, self.admin)
        r = self.client.get(self.u("ver"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Agregar bien")
        self.assertEqual(self.client.post(self.u("nueva_zona"), {"nombre": "Sala"}).status_code, 403)
