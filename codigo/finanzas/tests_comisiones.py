"""Pruebas de comisiones y cierre del mes (RF-53 a RF-56)."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from comun.pruebas import PruebaBase, crear_contrato, crear_propiedad, crear_usuario
from finanzas.models import EstadoLiquidacion, LiquidacionComision, Movimiento, Periodo, TipoMovimiento
from usuarios.models import Rol

MES = date(2026, 6, 1)


class ComisionesVistaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.contrato = crear_contrato(self.prop, self.admin, inicio=date(2026, 2, 1), externo=True,
                                       nombre="Gestora Andina")
        self.client.force_login(self.admin)

    def mov(self, monto, tipo=TipoMovimiento.INGRESO, cobro=True, dia=10):
        return Movimiento.objects.create(
            propiedad=self.prop, titularidad=self.prop.titularidad_vigente, tipo=tipo, es_cobro_alquiler=cobro,
            contrato=self.contrato if cobro else None, fecha=date(2026, 6, dia), concepto="Prueba",
            monto=Decimal(monto), registrado_por=self.admin)

    def post(self, nombre, *args, **datos):
        return self.client.post(reverse(f"finanzas:{nombre}", args=args),
                                {"propiedad": self.prop.codigo, "mes": "2026-06", **datos})

    def pagina(self, **extra):
        consulta = "&".join(f"{k}={v}" for k, v in {"propiedad": self.prop.codigo, "mes": "2026-06", **extra}.items())
        return self.client.get(f"{reverse('finanzas:comisiones')}?{consulta}")

    def test_porcentaje_solo_20_25_30_y_solo_administrador(self):
        self.post("porcentaje", self.contrato.pk, porcentaje="15")
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.porcentaje_comision, Decimal("20"))  # no cambia
        self.post("porcentaje", self.contrato.pk, porcentaje="25")
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.porcentaje_comision, Decimal("25"))
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertContains(self.pagina(), "25 %")
        self.assertEqual(self.post("porcentaje", self.contrato.pk, porcentaje="30").status_code, 403)
        self.client.force_login(self.duenio)
        self.assertEqual(self.pagina().status_code, 403)

    def test_ejemplo_rf55_calcular_revisar_y_confirmar(self):
        self.post("porcentaje", self.contrato.pk, porcentaje="20")
        self.mov("600", dia=5)
        self.mov("400", dia=20)
        self.mov("150", tipo=TipoMovimiento.EGRESO, cobro=False)
        r = self.pagina()
        self.assertContains(r, "Pendiente de liquidar")
        r = self.pagina(calcular=self.contrato.pk)
        self.assertContains(r, "Cobros incluidos")
        self.assertContains(r, "USD 600,00")
        self.assertContains(r, "USD 400,00")
        self.assertContains(r, "USD 200,00")
        self.post("liquidar", self.contrato.pk)
        liquidacion = LiquidacionComision.objects.get()
        self.assertEqual((liquidacion.base, liquidacion.comision), (Decimal("1000"), Decimal("200")))
        r = self.client.get(f"{reverse('finanzas:movimientos')}?propiedad={self.prop.codigo}&mes=2026-06")
        self.assertContains(r, "USD 650,00")
        self.assertNotContains(r, "Provisional")

    def test_nuevo_cobro_deja_pendiente_y_recalcular_actualiza_la_misma(self):
        self.post("porcentaje", self.contrato.pk, porcentaje="20")
        self.mov("1000")
        self.post("liquidar", self.contrato.pk)
        self.mov("500", dia=25)
        liquidacion = LiquidacionComision.objects.get()
        self.assertEqual(liquidacion.estado, EstadoLiquidacion.PENDIENTE_RECALCULO)
        self.assertContains(self.pagina(), "Recalcular comisión")
        self.post("liquidar", self.contrato.pk)
        liquidacion.refresh_from_db()
        self.assertEqual((liquidacion.comision, liquidacion.estado), (Decimal("300"), EstadoLiquidacion.VIGENTE))
        self.assertEqual(LiquidacionComision.objects.count(), 1)
        # Cambiar el porcentaje deja pendiente la liquidación del mes abierto.
        self.post("porcentaje", self.contrato.pk, porcentaje="30")
        liquidacion.refresh_from_db()
        self.assertEqual(liquidacion.estado, EstadoLiquidacion.PENDIENTE_RECALCULO)

    def test_sin_cobros_no_hay_liquidacion(self):
        self.post("porcentaje", self.contrato.pk, porcentaje="25")
        cobro = self.mov("800")
        self.post("liquidar", self.contrato.pk)
        cobro.delete()
        self.post("liquidar", self.contrato.pk)
        self.assertFalse(LiquidacionComision.objects.exists())
        self.assertContains(self.pagina(), "la comisión del mes es cero")

    def test_cierre_bloqueado_si_falta_liquidar_y_luego_cierra(self):
        self.mov("1000")
        self.mov("150", tipo=TipoMovimiento.EGRESO, cobro=False)
        r = self.post("cerrar", self.prop.codigo)
        self.assertFalse(Periodo.objects.get(mes=MES).cerrado)
        r = self.client.get(r.url)
        self.assertContains(r, "No se puede cerrar el mes")
        self.post("porcentaje", self.contrato.pk, porcentaje="20")
        self.post("liquidar", self.contrato.pk)
        self.post("cerrar", self.prop.codigo)
        periodo = Periodo.objects.get(mes=MES)
        self.assertTrue(periodo.cerrado)
        self.assertEqual((periodo.ingresos_brutos, periodo.egresos_operativos, periodo.comisiones, periodo.utilidad_neta),
                         (Decimal("1000"), Decimal("150"), Decimal("200"), Decimal("650")))
        self.assertEqual(periodo.cerrado_por, self.admin)
        r = self.client.get(f"{reverse('finanzas:movimientos')}?propiedad={self.prop.codigo}&mes=2026-06")
        self.assertContains(r, "Cerrado por")
        self.assertNotContains(r, "&editar=")
        self.assertContains(self.pagina(), "Período cerrado")
        self.assertNotContains(self.pagina(), "Calcular comisión")

    def test_solo_administrador_cierra(self):
        self.client.force_login(self.duenio)
        self.assertEqual(self.post("cerrar", self.prop.codigo).status_code, 403)
        r = self.client.get(f"{reverse('finanzas:movimientos')}?propiedad={self.prop.codigo}&mes=2026-06")
        self.assertNotContains(r, "Cerrar mes")
