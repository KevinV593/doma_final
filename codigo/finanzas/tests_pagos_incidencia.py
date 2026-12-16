"""Pago del daño de una incidencia como movimiento: ingreso si paga el inquilino, egreso si paga el propietario."""
from datetime import date
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, crear_contrato, crear_propiedad
from finanzas.models import Movimiento
from inventario.models import Afecta, EstadoIncidencia, Incidencia, Responsable


class PagoIncidenciaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.otra = crear_propiedad(self.admin, self.duenio)
        self.client.force_login(self.duenio)

    def incidencia(self, responsable=Responsable.PROPIETARIO, propiedad=None, **extra):
        propiedad = propiedad or self.prop
        return Incidencia.objects.create(
            propiedad=propiedad, titularidad=propiedad.titularidad_vigente, fecha_ocurrencia=date(2026, 3, 2),
            descripcion="Filtración en el baño", afecta=Afecta.INMUEBLE, responsable=responsable,
            monto_danio=Decimal("200"), registrado_por=self.duenio, **extra,
        )

    def pago(self, incidencia, tipo="egreso", propiedad=None, **extra):
        return Movimiento.objects.create(
            propiedad=propiedad or self.prop, titularidad=self.prop.titularidad_vigente, tipo=tipo,
            fecha=date(2026, 3, 10), concepto="Reparación", monto=Decimal("80"), incidencia=incidencia,
            registrado_por=self.duenio, **extra,
        )

    def falla(self, mensaje, funcion, *args, **kwargs):
        with self.assertRaisesMessage(IntegrityError, mensaje), transaction.atomic():
            funcion(*args, **kwargs)

    # Reglas de la base ------------------------------------------------------------------

    def test_tipo_segun_quien_paga(self):
        self.pago(self.incidencia(Responsable.PROPIETARIO), "egreso")
        self.pago(self.incidencia(Responsable.INQUILINO), "ingreso")
        regla = "es ingreso si paga el inquilino y egreso si paga el propietario"
        self.falla(regla, self.pago, self.incidencia(Responsable.PROPIETARIO), "ingreso")
        self.falla(regla, self.pago, self.incidencia(Responsable.INQUILINO), "egreso")

    def test_sin_responsable_o_anulada_no_admite_pagos(self):
        self.falla("quién paga el daño", self.pago, self.incidencia(""))
        anulada = self.incidencia(estado=EstadoIncidencia.ANULADA, motivo_anulacion="Duplicada",
                                  anulada_por=self.duenio, anulada_en=timezone.now())
        self.falla("incidencia anulada", self.pago, anulada)

    def test_pago_de_la_misma_propiedad(self):
        self.falla("movimiento_incidencia_de_la_misma_propiedad", self.pago, self.incidencia(propiedad=self.otra))

    def test_no_es_cobro_de_alquiler(self):
        contrato = crear_contrato(self.prop, self.admin)
        self.falla("movimiento_pago_de_incidencia_no_es_cobro", self.pago, self.incidencia(Responsable.INQUILINO),
                   tipo="ingreso", es_cobro_alquiler=True, contrato=contrato)

    def test_no_cambia_quien_paga_si_hay_pagos(self):
        incidencia = self.incidencia()
        incidencia.responsable = Responsable.INQUILINO
        incidencia.save()  # sin pagos sí se puede
        self.pago(incidencia, "ingreso")
        incidencia.responsable = Responsable.PROPIETARIO
        self.falla("no se puede cambiar quién paga", incidencia.save)

    # Pantallas --------------------------------------------------------------------------

    def test_registrar_pago_desde_la_incidencia(self):
        incidencia = self.incidencia()
        incidencia.factura.save("factura.pdf", ContentFile(b"%PDF-1.4 factura"))
        ver = self.client.get(reverse("incidencias:listado", args=[self.prop.codigo]), {"ver": incidencia.pk})
        self.assertContains(ver, "Registrar pago")
        url = f"{reverse('finanzas:movimientos')}?propiedad={self.prop.codigo}&nuevo=1&incidencia={incidencia.pk}"
        r = self.client.get(url)
        self.assertContains(r, "se registra como <strong>egreso</strong>")
        self.assertContains(r, f'value="{timezone.localdate():%Y-%m-%d}"')  # el campo de fecha llega lleno
        self.assertEqual(r.context["form_movimiento"]["monto"].value(), Decimal("200"))
        hoy = timezone.localdate()
        r = self.client.post(reverse("finanzas:nuevo", args=[self.prop.codigo]), {
            "incidencia": incidencia.pk, "tipo": "egreso", "fecha": hoy.isoformat(), "concepto": "Plomero",
            "monto": "120", "mes_vista": f"{hoy:%Y-%m}",
        })
        self.assertEqual(r.status_code, 302)
        pago = incidencia.pagos.get()
        self.assertEqual(pago.tipo, "egreso")
        self.assertTrue(pago.comprobante.name.endswith(".pdf"))  # usa la factura de la incidencia
        ver = self.client.get(reverse("incidencias:listado", args=[self.prop.codigo]), {"ver": incidencia.pk})
        self.assertContains(ver, "Plomero")
        self.assertEqual(ver.context["total_pagado"], Decimal("120"))
        # Prellenado con lo que falta por pagar
        r = self.client.get(url)
        self.assertEqual(r.context["form_movimiento"]["monto"].value(), Decimal("80"))

    def test_el_formulario_rechaza_el_tipo_contrario(self):
        incidencia = self.incidencia(Responsable.INQUILINO)
        hoy = timezone.localdate()
        r = self.client.post(reverse("finanzas:nuevo", args=[self.prop.codigo]), {
            "incidencia": incidencia.pk, "tipo": "egreso", "fecha": hoy.isoformat(), "concepto": "Reposición",
            "monto": "50", "mes_vista": f"{hoy:%Y-%m}",
        })
        self.assertContains(r, "Paga el inquilino: se registra como ingreso.")
        self.assertFalse(Movimiento.objects.exists())

    def test_sin_responsable_no_hay_boton(self):
        incidencia = self.incidencia("")
        ver = self.client.get(reverse("incidencias:listado", args=[self.prop.codigo]), {"ver": incidencia.pk})
        self.assertNotContains(ver, "Registrar pago")
        self.assertContains(ver, "Indica quién paga el daño")
        url = f"{reverse('finanzas:movimientos')}?propiedad={self.prop.codigo}&nuevo=1&incidencia={incidencia.pk}"
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_editar_incidencia_bloquea_quien_paga_con_pagos(self):
        incidencia = self.incidencia(Responsable.INQUILINO)
        self.pago(incidencia, "ingreso")
        r = self.client.get(reverse("incidencias:listado", args=[self.prop.codigo]), {"editar": incidencia.pk})
        self.assertContains(r, "Ya tiene pagos registrados: no se puede cambiar.")
