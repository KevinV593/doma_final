"""Pruebas de la pantalla de contratos (RF-31 a RF-40, RF-57)."""
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario
from contratos.models import AdministradorExterno, Contrato, Entrega, Inquilino, VersionContrato
from contratos.servicios import sumar_meses
from inventario.models import Bien, EstadoInventario
from propiedades.consultas import contrato_vigente
from propiedades.servicios import dar_de_baja
from usuarios.models import Rol


def pdf(nombre="contrato.pdf", contenido=b"%PDF-1.4 contrato notarizado"):
    return SimpleUploadedFile(nombre, contenido, content_type="application/pdf")


class ContratosVistaBase(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)

    def u(self, nombre, *args):
        return reverse(f"contratos:{nombre}", args=[self.prop.codigo, *args])

    def datos(self, **cambios):
        datos = {
            "modalidad": "renta_fija",
            "tipo_contraparte": "inquilino",
            "inquilino_registrado": "nueva",
            "administrador_registrado": "",
            "contraparte": "  Camila   Valencia ",
            "fecha_inicio": "2026-08-01",
            "fecha_fin": "2027-07-31",
            "monto_anticresis": "",
            "plazo_meses": "",
            "entrega": "sin_entrega",
            "documento": pdf(),
        }
        datos.update(cambios)
        return datos

    def agregar_bien(self):
        bien = Bien.objects.create(inventario=self.prop.inventario, nombre="Refrigeradora", cantidad=1,
                                   estado_conservacion="bueno", valor_unitario=Decimal("600"))
        self.prop.inventario.estado = EstadoInventario.CON_BIENES
        self.prop.inventario.save()
        return bien


class RegistrarContratoTests(ContratosVistaBase):
    def test_pagina_muestra_propiedad_y_listado_de_bienes(self):
        self.agregar_bien()
        r = self.client.get(self.u("listado") + "?nuevo=1")
        self.assertContains(r, "Registrar contrato")
        self.assertContains(r, self.prop.direccion)
        self.assertContains(r, "Propiedad seleccionada")
        self.assertContains(r, "Refrigeradora")
        self.assertContains(r, "Sin contrato vigente")

    def test_revisar_muestra_resumen_y_guarda_el_pdf_en_espera(self):
        r = self.client.post(self.u("registrar"), {**self.datos(), "paso": "revisar"})
        self.assertContains(r, "Revisar datos del contrato")
        self.assertContains(r, "Camila Valencia")
        self.assertContains(r, "01/08/2026 – 31/07/2027")
        self.assertContains(r, "contrato.pdf")
        self.assertEqual(Contrato.objects.count(), 0)
        token = r.context["adjunto_contrato"]["token"]
        # La confirmación reenvía el formulario sin el archivo: se usa el que quedó en espera.
        datos = self.datos(documento="")
        datos.pop("documento")
        r = self.client.post(self.u("registrar"), {**datos, "documento_token": token, "paso": "guardar"})
        self.assertRedirects(r, self.u("listado"))
        contrato = Contrato.objects.get()
        self.assertEqual(contrato.inquilino.nombre, "Camila Valencia")
        self.assertEqual(contrato.titularidad, self.prop.titularidad_vigente)
        version = contrato.versiones.get()
        self.assertEqual((version.numero, version.fecha_efectiva), (1, date(2026, 8, 1)))
        self.assertEqual(version.entrega, Entrega.SIN_ENTREGA)
        self.assertTrue(version.inventario_pendiente)
        self.assertEqual(version.documento_nombre, "contrato.pdf")
        self.assertEqual(len(version.sha256), 64)
        self.assertEqual(self.client.session["adjuntos_pendientes"], {})

    def test_contraparte_existente_se_reutiliza_sin_distinguir_tildes(self):
        Inquilino.obtener_o_crear("Camila Valencia")
        self.client.post(self.u("registrar"), self.datos(contraparte="camila  valéncia"))
        self.assertEqual(Inquilino.objects.count(), 1)
        self.assertEqual(Contrato.objects.get().inquilino.nombre, "Camila Valencia")

    def test_administrador_externo_se_registra_en_su_tabla(self):
        self.client.post(self.u("registrar"), self.datos(tipo_contraparte="administrador_externo", administrador_registrado="nueva", contraparte="Gestora Andina"))
        contrato = Contrato.objects.get()
        self.assertEqual(contrato.administrador_externo.nombre, "Gestora Andina")
        self.assertIsNone(contrato.inquilino)
        self.assertEqual(AdministradorExterno.objects.count(), 1)

    def test_administrador_registrado_aparece_en_otra_propiedad_y_se_elige(self):
        self.client.post(self.u("registrar"), self.datos(tipo_contraparte="administrador_externo", administrador_registrado="nueva", contraparte="Gestora Andina"))
        gestora = AdministradorExterno.objects.get()
        otra = crear_propiedad(self.admin, self.duenio)
        url = reverse("contratos:listado", args=[otra.codigo])
        r = self.client.get(url + "?nuevo=1")
        self.assertContains(r, f'<option value="{gestora.pk}">Gestora Andina</option>', html=True)
        r = self.client.post(
            reverse("contratos:registrar", args=[otra.codigo]),
            self.datos(tipo_contraparte="administrador_externo", administrador_registrado=str(gestora.pk), contraparte=""),
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Contrato.objects.get(propiedad=otra).administrador_externo, gestora)
        self.assertEqual(AdministradorExterno.objects.count(), 1)

    def test_inquilino_registrado_se_elige_de_la_lista(self):
        camila = Inquilino.obtener_o_crear("Camila Valencia")[0]
        r = self.client.get(self.u("listado") + "?nuevo=1")
        self.assertContains(r, f'<option value="{camila.pk}">Camila Valencia</option>', html=True)
        self.client.post(self.u("registrar"), self.datos(inquilino_registrado=str(camila.pk), contraparte=""))
        self.assertEqual(Contrato.objects.get().inquilino, camila)

    def test_sin_elegir_contraparte_se_pide_seleccionar(self):
        Inquilino.obtener_o_crear("Camila Valencia")
        r = self.client.post(self.u("registrar"), self.datos(inquilino_registrado="", contraparte="Otra"))
        self.assertContains(r, "Selecciona un inquilino registrado o elige «Registrar uno nuevo».")
        self.assertEqual(Contrato.objects.count(), 0)

    def test_lista_del_otro_tipo_no_interfiere(self):
        r = self.client.post(self.u("registrar"), self.datos(administrador_registrado="999"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Contrato.objects.get().inquilino.nombre, "Camila Valencia")

    def test_anticresis_calcula_la_fecha_de_fin(self):
        self.client.post(self.u("registrar"), self.datos(
            modalidad="anticresis", fecha_fin="", monto_anticresis="15000", plazo_meses="24", fecha_inicio="2026-01-31"))
        contrato = Contrato.objects.get()
        self.assertEqual(contrato.fecha_fin, date(2028, 1, 31))
        self.assertEqual(contrato.monto_anticresis, Decimal("15000"))
        self.assertEqual(sumar_meses(date(2026, 1, 31), 1), date(2026, 2, 28))

    def test_anticresis_exige_monto_y_plazo(self):
        r = self.client.post(self.u("registrar"), self.datos(modalidad="anticresis"))
        self.assertContains(r, "Ingresa el monto inicial de la anticresis.")
        self.assertContains(r, "Ingresa el plazo en meses.")
        self.assertEqual(Contrato.objects.count(), 0)

    def test_rechaza_fin_anterior_y_superposicion(self):
        r = self.client.post(self.u("registrar"), self.datos(fecha_fin="2026-07-01"))
        self.assertContains(r, "La fecha de fin no puede ser anterior a la fecha de inicio.")
        crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 12, 31))
        r = self.client.post(self.u("registrar"), self.datos())
        self.assertContains(r, "La vigencia se superpone con la de otro contrato de esta propiedad.")
        self.assertEqual(Contrato.objects.count(), 1)

    def test_pdf_obligatorio_y_validado(self):
        datos = self.datos()
        datos.pop("documento")
        r = self.client.post(self.u("registrar"), datos)
        self.assertContains(r, "Adjunta el contrato notarizado en PDF.")
        r = self.client.post(self.u("registrar"), self.datos(documento=pdf("contrato.docx")))
        self.assertContains(r, "El archivo debe estar en formato PDF (.pdf).")
        r = self.client.post(self.u("registrar"), self.datos(documento=pdf(contenido=b"no es pdf")))
        self.assertContains(r, "El archivo no es un PDF válido.")
        self.assertEqual(Contrato.objects.count(), 0)

    def test_pdf_valido_se_conserva_si_otro_campo_falla(self):
        r = self.client.post(self.u("registrar"), self.datos(contraparte=""))
        self.assertContains(r, "Escribe el nombre del nuevo inquilino.")
        self.assertContains(r, "Adjunto. Elige otro archivo solo si quieres reemplazarlo.")
        token = r.context["adjunto_contrato"]["token"]
        datos = self.datos()
        datos.pop("documento")
        self.client.post(self.u("registrar"), {**datos, "documento_token": token})
        self.assertEqual(Contrato.objects.count(), 1)

    def test_token_de_otra_sesion_no_sirve(self):
        datos = self.datos()
        datos.pop("documento")
        r = self.client.post(self.u("registrar"), {**datos, "documento_token": "a" * 32})
        self.assertContains(r, "Adjunta el contrato notarizado en PDF.")

    def test_entrega_con_bienes(self):
        r = self.client.post(self.u("registrar"), self.datos(entrega="con_entrega"))
        self.assertContains(r, "solo puede continuar sin entrega de bienes")
        self.agregar_bien()
        self.client.post(self.u("registrar"), self.datos(entrega="con_entrega"))
        version = VersionContrato.objects.get()
        self.assertEqual(version.entrega, Entrega.CON_ENTREGA)
        self.assertFalse(version.inventario_pendiente)

    def test_permisos(self):
        otro = crear_usuario(Rol.PROPIETARIO)
        self.client.force_login(otro)
        self.assertEqual(self.client.get(self.u("listado")).status_code, 404)
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.get(self.u("listado")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.u("listado")).status_code, 200)

    def test_propiedad_de_baja_solo_consulta(self):
        crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 3, 31))
        dar_de_baja(self.prop, self.admin)
        r = self.client.get(self.u("listado"))
        self.assertNotContains(r, 'data-bs-target="#ventana-contrato"')
        self.assertContains(r, "Dada de baja")
        self.assertEqual(self.client.post(self.u("registrar"), self.datos()).status_code, 403)


class ConsultaYVersionesTests(ContratosVistaBase):
    def setUp(self):
        super().setUp()
        hoy = timezone.localdate()
        self.contrato = crear_contrato(self.prop, self.admin, inicio=hoy - timedelta(days=60), fin=hoy + timedelta(days=30))

    def test_historial_y_descarga_del_pdf(self):
        r = self.client.get(self.u("listado"))
        self.assertContains(r, "Contrato vigente")
        self.assertContains(r, "Juan Pérez")
        self.assertContains(r, "Sin entrega de bienes")
        self.assertContains(r, "Aplica hoy")
        r = self.client.get(self.u("pdf", self.contrato.pk, 1))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertIn("contrato_v1.pdf", r["Content-Disposition"])
        self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4 contrato de prueba")

    def test_titular_anterior_no_descarga(self):
        cambiar_titular(self.prop, crear_usuario(), self.admin, timezone.now())
        self.assertEqual(self.client.get(self.u("pdf", self.contrato.pk, 1)).status_code, 404)

    def test_renovacion_con_nueva_fecha_de_fin(self):
        hoy = timezone.localdate()
        nuevo_fin = hoy + timedelta(days=400)
        r = self.client.post(self.u("nueva_version", self.contrato.pk), {
            "fecha_efectiva": (hoy + timedelta(days=31)).isoformat(), "fecha_fin": nuevo_fin.isoformat(),
            "entrega": "sin_entrega", "documento": pdf("renovacion.pdf"), "paso": "revisar"})
        self.assertContains(r, "Revisar datos de la renovación")
        self.assertContains(r, "renovacion.pdf")
        token = r.context["adjunto_version"]["token"]
        r = self.client.post(self.u("nueva_version", self.contrato.pk), {
            "fecha_efectiva": (hoy + timedelta(days=31)).isoformat(), "fecha_fin": nuevo_fin.isoformat(),
            "entrega": "sin_entrega", "documento_token": token})
        self.assertRedirects(r, self.u("listado"))
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.fecha_fin, nuevo_fin)
        self.assertEqual(self.contrato.versiones.count(), 2)
        self.assertEqual(self.contrato.versiones.last().titularidad, self.prop.titularidad_vigente)

    def test_version_valida_fechas(self):
        hoy = timezone.localdate()
        base = {"entrega": "sin_entrega", "documento": pdf()}
        r = self.client.post(self.u("nueva_version", self.contrato.pk),
                             {**base, "fecha_efectiva": (hoy - timedelta(days=60)).isoformat()})
        self.assertContains(r, "Debe ser posterior a la fecha efectiva de la versión anterior")
        r = self.client.post(self.u("nueva_version", self.contrato.pk),
                             {**base, "documento": pdf(), "fecha_efectiva": (hoy + timedelta(days=90)).isoformat()})
        self.assertContains(r, "Es posterior al fin del contrato")
        crear_contrato(self.prop, self.admin, inicio=hoy + timedelta(days=100), fin=hoy + timedelta(days=200), nombre="Otra")
        r = self.client.post(self.u("nueva_version", self.contrato.pk), {
            **base, "documento": pdf(), "fecha_efectiva": hoy.isoformat(),
            "fecha_fin": (hoy + timedelta(days=150)).isoformat()})
        self.assertContains(r, "La vigencia se superpone")
        self.assertEqual(self.contrato.versiones.count(), 1)

    def test_version_tras_cambio_de_titular_usa_la_titularidad_vigente(self):
        nuevo = crear_usuario()
        cambiar_titular(self.prop, nuevo, self.admin, timezone.now())
        self.client.force_login(nuevo)
        hoy = timezone.localdate()
        self.client.post(self.u("nueva_version", self.contrato.pk), {
            "fecha_efectiva": hoy.isoformat(), "entrega": "sin_entrega", "documento": pdf()})
        version = self.contrato.versiones.get(numero=2)
        self.assertEqual(version.titularidad.propietario, nuevo)
        self.assertNotEqual(self.contrato.titularidad, version.titularidad)

    def test_terminar_contrato(self):
        r = self.client.get(self.u("listado"))
        self.assertContains(r, "Terminar contrato")
        r = self.client.post(self.u("terminar", self.contrato.pk))
        self.assertRedirects(r, self.u("listado"))
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.fecha_fin, timezone.localdate())
        self.assertEqual(self.contrato.terminado_por, self.duenio)
        self.assertIsNone(contrato_vigente(self.prop))
        r = self.client.get(self.u("listado"))
        self.assertContains(r, "Terminado")
        self.assertContains(r, "Sin contrato vigente")
        # Un contrato terminado no admite otra terminación ni nuevas versiones.
        self.client.post(self.u("terminar", self.contrato.pk))
        r = self.client.post(self.u("nueva_version", self.contrato.pk), {}, follow=True)
        self.assertContains(r, "no admite nuevas versiones")
