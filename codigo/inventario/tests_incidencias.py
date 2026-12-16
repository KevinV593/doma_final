"""Pruebas de la pantalla de incidencias (RF-41 a RF-47)."""
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, crear_version
from inventario.models import Afecta, Bien, EstadoIncidencia, Incidencia
from inventario.servicios import retirar_bien
from propiedades.servicios import dar_de_baja
from usuarios.models import Rol


def pdf(nombre="factura.pdf", contenido=b"%PDF-1.4 factura"):
    return SimpleUploadedFile(nombre, contenido, content_type="application/pdf")


class IncidenciasVistaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.bien = Bien.objects.create(inventario=self.prop.inventario, nombre="Refrigeradora", cantidad=1,
                                        estado_conservacion="bueno", valor_unitario=Decimal("600"))
        self.client.force_login(self.duenio)

    def u(self, nombre, *args):
        return reverse(f"incidencias:{nombre}", args=[self.prop.codigo, *args])

    def datos(self, **cambios):
        datos = {"fecha_ocurrencia": "2026-03-10", "descripcion": " Puerta rayada ", "afecta": "inmueble",
                 "bien": "", "responsable": "", "monto_danio": ""}
        datos.update(cambios)
        return datos

    def test_registrar_sin_costo_y_sin_contrato(self):
        r = self.client.post(self.u("nueva"), self.datos())
        incidencia = Incidencia.objects.get()
        self.assertRedirects(r, self.u("listado") + f"?ver={incidencia.pk}", fetch_redirect_response=False)
        self.assertEqual(incidencia.descripcion, "Puerta rayada")
        self.assertIsNone(incidencia.monto_danio)
        self.assertIsNone(incidencia.version_contrato)
        self.assertEqual(incidencia.titularidad, self.prop.titularidad_vigente)
        r = self.client.get(r.url)
        self.assertContains(r, "No había un contrato vigente en esa fecha.")
        self.assertContains(r, "Por definir")

    def test_bien_con_contrato_vincula_la_version_de_esa_fecha(self):
        contrato = crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1))
        crear_version(contrato, self.admin, numero=2, fecha_efectiva=date(2026, 5, 1))
        self.client.post(self.u("nueva"), self.datos(
            afecta="bien", bien=str(self.bien.pk), responsable="inquilino", monto_danio="120.50",
            factura_archivo=pdf()))
        incidencia = Incidencia.objects.get()
        self.assertEqual(incidencia.bien, self.bien)
        self.assertEqual(incidencia.version_contrato.numero, 1)
        self.assertEqual(incidencia.monto_danio, Decimal("120.50"))
        self.assertEqual(incidencia.responsable, "inquilino")
        r = self.client.get(self.u("factura", incidencia.pk))
        self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4 factura")
        # Al editar la fecha se actualiza la versión (RF-46).
        self.client.post(self.u("editar", incidencia.pk), self.datos(
            fecha_ocurrencia="2026-06-01", afecta="bien", bien=str(self.bien.pk), monto_danio="120.50"))
        incidencia.refresh_from_db()
        self.assertEqual(incidencia.version_contrato.numero, 2)
        self.assertTrue(incidencia.factura)
        r = self.client.get(self.u("listado") + f"?ver={incidencia.pk}")
        self.assertContains(r, "Versión 2")
        self.assertContains(r, "contrato_v2.pdf")

    def test_validaciones(self):
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        r = self.client.post(self.u("nueva"), self.datos(fecha_ocurrencia=manana, afecta="bien", descripcion=""))
        self.assertContains(r, "La fecha de la incidencia no puede ser futura.")
        self.assertContains(r, "Describe lo que ocurrió.")
        self.assertContains(r, "Selecciona el bien afectado.")
        r = self.client.post(self.u("nueva"), self.datos(monto_danio="-5", factura_archivo=pdf("f.txt")))
        self.assertContains(r, "El monto no puede ser negativo.")
        self.assertContains(r, "El archivo debe estar en formato PDF (.pdf).")
        otra = crear_propiedad(self.admin, self.duenio)
        ajeno = Bien.objects.create(inventario=otra.inventario, nombre="Mesa", cantidad=1,
                                    estado_conservacion="bueno", valor_unitario=Decimal("1"))
        r = self.client.post(self.u("nueva"), self.datos(afecta="bien", bien=str(ajeno.pk)))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Incidencia.objects.count(), 0)

    def test_factura_valida_se_conserva_si_otro_campo_falla(self):
        r = self.client.post(self.u("nueva"), self.datos(descripcion="", factura_archivo=pdf()))
        token = r.context["adjunto_factura"]["token"]
        self.client.post(self.u("nueva"), self.datos(factura_token=token))
        self.assertTrue(Incidencia.objects.get().factura)

    def test_listado_ordenado_y_filtrado(self):
        for dia, texto in ((5, "Primera"), (20, "Segunda")):
            self.client.post(self.u("nueva"), self.datos(fecha_ocurrencia=f"2026-04-{dia:02d}", descripcion=texto))
        r = self.client.get(self.u("listado"))
        contenido = r.content.decode()
        self.assertLess(contenido.index("Segunda"), contenido.index("Primera"))
        primera = Incidencia.objects.get(descripcion="Primera")
        self.client.post(self.u("anular", primera.pk), {"motivo": "Duplicada"})
        r = self.client.get(self.u("listado") + "?estado=activa")
        self.assertContains(r, "Segunda")
        self.assertNotContains(r, "Primera")
        r = self.client.get(self.u("listado") + "?estado=anulada")
        self.assertContains(r, "Primera")

    def test_anular_pide_motivo_y_conserva_datos(self):
        self.client.post(self.u("nueva"), self.datos(factura_archivo=pdf()))
        incidencia = Incidencia.objects.get()
        r = self.client.get(self.u("listado") + f"?anular={incidencia.pk}")
        self.assertContains(r, "Puerta rayada")
        r = self.client.post(self.u("anular", incidencia.pk), {"motivo": "  "})
        self.assertContains(r, "Escribe el motivo de la anulación.")
        self.client.post(self.u("anular", incidencia.pk), {"motivo": "Registrada por error"})
        incidencia.refresh_from_db()
        self.assertEqual(incidencia.estado, EstadoIncidencia.ANULADA)
        self.assertEqual(incidencia.anulada_por, self.duenio)
        self.assertTrue(incidencia.factura)
        r = self.client.get(self.u("listado") + f"?ver={incidencia.pk}")
        self.assertContains(r, "Motivo: Registrada por error")
        self.assertNotContains(r, f"?editar={incidencia.pk}")
        self.assertEqual(self.client.post(self.u("editar", incidencia.pk), self.datos()).status_code, 403)

    def test_bien_retirado_conserva_el_vinculo(self):
        self.client.post(self.u("nueva"), self.datos(afecta="bien", bien=str(self.bien.pk)))
        retirar_bien(self.bien, self.admin)
        r = self.client.get(self.u("listado"))
        self.assertContains(r, "(retirado)")
        incidencia = Incidencia.objects.get()
        r = self.client.get(self.u("listado") + f"?editar={incidencia.pk}")
        self.assertContains(r, "Refrigeradora (retirado)")

    def test_titularidad_anterior_solo_consulta(self):
        self.client.post(self.u("nueva"), self.datos())
        incidencia = Incidencia.objects.get()
        nuevo = crear_usuario()
        cambiar_titular(self.prop, nuevo, self.admin, timezone.now())
        self.assertEqual(self.client.get(self.u("listado")).status_code, 404)
        self.client.force_login(nuevo)
        r = self.client.get(self.u("listado") + f"?ver={incidencia.pk}")
        self.assertContains(r, "Registrada con una titularidad anterior")
        self.assertEqual(self.client.post(self.u("anular", incidencia.pk), {"motivo": "x"}).status_code, 403)

    def test_baja_y_permisos(self):
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.get(self.u("listado")).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(self.u("nueva"), self.datos())
        dar_de_baja(self.prop, self.admin)
        r = self.client.get(self.u("listado"))
        self.assertNotContains(r, 'data-bs-target="#ventana-incidencia"')
        self.assertEqual(self.client.post(self.u("nueva"), self.datos()).status_code, 403)
        self.assertEqual(Incidencia.objects.filter(afecta=Afecta.INMUEBLE).count(), 1)
