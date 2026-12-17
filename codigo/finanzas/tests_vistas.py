"""Pruebas de la pantalla de movimientos (RF-48 a RF-52)."""
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario
from contratos.models import Modalidad
from finanzas.consultas import resumen_del_mes
from finanzas.models import LiquidacionComision, Movimiento, Periodo
from usuarios.models import Rol


def pdf(nombre="comprobante.pdf"):
    return SimpleUploadedFile(nombre, b"%PDF-1.4 comprobante", content_type="application/pdf")


class MovimientosVistaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)

    def lista(self, mes="2026-03", **extra):
        consulta = "&".join(f"{k}={v}" for k, v in {"propiedad": self.prop.codigo, "mes": mes, **extra}.items())
        return f"{reverse('finanzas:movimientos')}?{consulta}"

    def u(self, nombre, *args):
        return reverse(f"finanzas:{nombre}", args=[self.prop.codigo, *args])

    def datos(self, **cambios):
        datos = {"tipo": "egreso", "fecha": "2026-03-10", "concepto": " Pintura  de fachada ", "monto": "150",
                 "mes_vista": "2026-03"}
        datos.update(cambios)
        return datos

    def cerrar(self, mes):
        periodo = Periodo.obtener(self.prop, mes)
        Periodo.objects.filter(pk=periodo.pk).update(
            cerrado_en=timezone.now(), cerrado_por=self.admin, ingresos_brutos=0, egresos_operativos=0,
            comisiones=0, utilidad_neta=0)

    def test_registrar_egreso_con_comprobante(self):
        r = self.client.post(self.u("nuevo"), self.datos(comprobante_archivo=pdf()))
        self.assertRedirects(r, self.lista(), fetch_redirect_response=False)
        m = Movimiento.objects.get()
        self.assertEqual((m.concepto, m.periodo.mes), ("Pintura de fachada", date(2026, 3, 1)))
        self.assertEqual(m.titularidad, self.prop.titularidad_vigente)
        r = self.client.get(self.lista())
        self.assertContains(r, "Movimiento registrado en marzo de 2026.")
        self.assertContains(r, "Pintura de fachada")
        r = self.client.get(self.u("comprobante", m.pk))
        self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4 comprobante")

    def test_validaciones(self):
        r = self.client.post(self.u("nuevo"), self.datos(monto="0", concepto="", fecha="2025-12-31"))
        self.assertContains(r, "El monto debe ser mayor que cero.")
        self.assertContains(r, "Escribe el concepto.")
        self.assertContains(r, "No puede ser anterior a la fecha efectiva de la titularidad vigente (01/01/2026).")
        self.cerrar(date(2026, 3, 1))
        r = self.client.post(self.u("nuevo"), self.datos())
        self.assertContains(r, "El período de 03/2026 está cerrado")
        self.assertEqual(Movimiento.objects.count(), 0)

    def test_cobro_de_alquiler(self):
        contrato = crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 2, 28))
        anticresis = crear_contrato(self.prop, self.admin, inicio=date(2026, 4, 1), modalidad=Modalidad.ANTICRESIS,
                                    fin=date(2027, 4, 1), monto_anticresis=Decimal("5000"), plazo_meses=12)
        r = self.client.get(self.lista(nuevo=1))
        self.assertContains(r, f'value="{contrato.pk}"')
        self.assertNotContains(r, f'value="{anticresis.pk}"')
        r = self.client.post(self.u("nuevo"), self.datos(es_cobro_alquiler="on", tipo="egreso"))
        self.assertContains(r, "Un cobro de alquiler es un ingreso.")
        self.assertContains(r, "Selecciona el contrato del cobro de alquiler.")
        r = self.client.post(self.u("nuevo"), self.datos(es_cobro_alquiler="on", tipo="ingreso", contrato=contrato.pk,
                                                         fecha="2026-01-15"))
        self.assertContains(r, "El contrato inicia el 01/02/2026")
        # Cobro atrasado de un contrato que ya terminó (RF-48).
        self.client.post(self.u("nuevo"), self.datos(es_cobro_alquiler="on", tipo="ingreso", contrato=contrato.pk,
                                                     concepto="Alquiler de febrero"))
        m = Movimiento.objects.get()
        self.assertEqual(m.contrato, contrato)
        self.assertTrue(m.es_cobro_alquiler)

    def test_corregir_cambia_de_mes_y_actualiza_ambos(self):
        self.client.post(self.u("nuevo"), self.datos())
        m = Movimiento.objects.get()
        r = self.client.post(self.u("editar", m.pk), self.datos(fecha="2026-04-02", monto="200", tipo="ingreso",
                                                               concepto="Depósito"))
        self.assertRedirects(r, self.lista("2026-04"), fetch_redirect_response=False)
        self.assertEqual(resumen_del_mes(self.prop, date(2026, 3, 1)).egresos, Decimal("0"))
        self.assertEqual(resumen_del_mes(self.prop, date(2026, 4, 1)).ingresos, Decimal("200"))
        self.assertContains(self.client.get(r.url), "Se actualizaron los totales de ambos meses.")
        self.cerrar(date(2026, 5, 1))
        r = self.client.post(self.u("editar", m.pk), self.datos(fecha="2026-05-02"))
        self.assertContains(r, "está cerrado")

    def test_eliminar_con_confirmacion(self):
        self.client.post(self.u("nuevo"), self.datos())
        m = Movimiento.objects.get()
        r = self.client.get(self.lista(eliminar=m.pk))
        self.assertContains(r, "Eliminar movimiento")
        self.assertContains(r, "USD 150,00")
        self.client.post(self.u("eliminar", m.pk))
        self.assertFalse(Movimiento.objects.exists())
        self.assertEqual(resumen_del_mes(self.prop, date(2026, 3, 1)).egresos, Decimal("0"))

    def test_resumen_y_utilidad_provisional(self):
        contrato = crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1), externo=True, porcentaje=20)
        self.client.post(self.u("nuevo"), self.datos(es_cobro_alquiler="on", tipo="ingreso", contrato=contrato.pk,
                                                     monto="1000", concepto="Alquiler"))
        self.client.post(self.u("nuevo"), self.datos())
        r = self.client.get(self.lista())
        self.assertContains(r, "Provisional")
        self.assertContains(r, "sin comisión liquidada")
        self.assertContains(r, "USD 850,00")
        LiquidacionComision.objects.create(contrato=contrato, periodo=Periodo.obtener(self.prop, date(2026, 3, 1)),
                                           base=Decimal("1000"), porcentaje=Decimal("20"), comision=Decimal("200"),
                                           calculada_por=self.admin)
        r = self.client.get(self.lista())
        self.assertNotContains(r, "Provisional")
        self.assertContains(r, "USD 650,00")  # ejemplo del RF-55

    def test_contador_consulta_sin_registrar(self):
        self.client.post(self.u("nuevo"), self.datos())
        contador = crear_usuario(Rol.CONTADOR)
        self.client.force_login(contador)
        self.assertRedirects(self.client.get("/"), reverse("finanzas:movimientos"), fetch_redirect_response=False)
        r = self.client.get(self.lista())
        self.assertContains(r, "Pintura de fachada")
        self.assertNotContains(r, 'data-bs-target="#ventana-movimiento"')
        self.assertEqual(self.client.post(self.u("nuevo"), self.datos()).status_code, 403)

    def test_titularidad_anterior_solo_consulta(self):
        self.client.post(self.u("nuevo"), self.datos())
        m = Movimiento.objects.get()
        nuevo = crear_usuario()
        cambiar_titular(self.prop, nuevo, self.admin, timezone.now())
        self.assertEqual(self.client.get(self.lista()).status_code, 404)
        self.client.force_login(nuevo)
        r = self.client.get(self.lista())
        self.assertContains(r, "Pintura de fachada")
        self.assertNotContains(r, f"editar={m.pk}")
        self.assertEqual(self.client.post(self.u("eliminar", m.pk)).status_code, 403)

    def test_otro_propietario_no_ve(self):
        self.client.force_login(crear_usuario())
        self.assertEqual(self.client.get(self.lista()).status_code, 404)
        otra = crear_propiedad(self.admin, self.duenio)
        self.assertEqual(self.client.post(reverse("finanzas:nuevo", args=[otra.codigo]), self.datos()).status_code, 404)


class SelectorDeMesTests(PruebaBase):
    def setUp(self):
        super().setUp()
        from comun.pruebas import crear_propiedad, crear_usuario
        from usuarios.models import Rol
        self.admin = crear_usuario(Rol.ADMINISTRADOR)
        self.prop = crear_propiedad(self.admin, crear_usuario())
        self.client.force_login(self.admin)

    def test_mes_en_espanol_y_lectura_sin_javascript(self):
        from django.urls import reverse
        r = self.client.get(reverse("finanzas:movimientos"), {"propiedad": self.prop.codigo, "mes": "2026-08"})
        self.assertContains(r, '<option value="08" selected>Agosto</option>', html=True)
        self.assertNotContains(r, 'type="month"')
        r = self.client.get(reverse("finanzas:movimientos"), {"propiedad": self.prop.codigo, "mes_a": "2026", "mes_m": "03"})
        self.assertEqual(r.context["mes"].month, 3)

    def test_mes_cerrado_sin_boton_registrar(self):
        from datetime import date
        from django.urls import reverse
        from finanzas.comisiones import cerrar_periodo
        cerrar_periodo(self.prop, date(2026, 3, 1), self.admin)
        r = self.client.get(reverse("finanzas:movimientos"), {"propiedad": self.prop.codigo, "mes": "2026-03"})
        self.assertNotContains(r, 'data-bs-target="#ventana-movimiento"')
        r = self.client.get(reverse("finanzas:movimientos"), {"propiedad": self.prop.codigo, "mes": "2026-04"})
        self.assertContains(r, 'data-bs-target="#ventana-movimiento"')
