from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, momento
from contratos.models import Modalidad
from finanzas.models import EstadoLiquidacion, LiquidacionComision, Movimiento, Periodo, TipoMovimiento
from usuarios.models import Rol


class FinanzasBase(PruebaBase):
    def setUp(self):
        super().setUp()
        self.propiedad = crear_propiedad(self.admin, self.duenio)

    def movimiento(self, fecha, monto="100", tipo=TipoMovimiento.EGRESO, contrato=None, propiedad=None):
        propiedad = propiedad or self.propiedad
        return Movimiento.objects.create(
            propiedad=propiedad, titularidad=propiedad.titularidad_vigente, tipo=tipo,
            es_cobro_alquiler=contrato is not None, contrato=contrato, fecha=fecha,
            concepto="Prueba", monto=Decimal(monto), registrado_por=self.admin)

    def cobro(self, contrato, fecha, monto="1000"):
        return self.movimiento(fecha, monto, TipoMovimiento.INGRESO, contrato)

    def liquidar(self, contrato, periodo, base, porcentaje):
        return LiquidacionComision.objects.create(
            contrato=contrato, periodo=periodo, base=Decimal(base), porcentaje=Decimal(porcentaje),
            comision=(Decimal(base) * Decimal(porcentaje) / 100).quantize(Decimal("0.01")), calculada_por=self.admin)

    def cerrar(self, periodo):
        periodo.cerrado_en = timezone.now()
        periodo.cerrado_por = self.admin
        periodo.ingresos_brutos = periodo.egresos_operativos = periodo.comisiones = periodo.utilidad_neta = Decimal("0")
        periodo.save()


class MovimientoTests(FinanzasBase):
    def test_periodo_asignado_por_mes(self):
        m = self.movimiento(date(2026, 6, 15))
        self.assertEqual(m.periodo.mes, date(2026, 6, 1))
        self.assertEqual(Periodo.objects.filter(propiedad=self.propiedad).count(), 1)

    def test_monto_mayor_que_cero(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movimiento(date(2026, 6, 15), monto="0")

    def test_cobro_de_alquiler_exige_contrato_de_la_misma_propiedad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movimiento.objects.create(propiedad=self.propiedad, titularidad=self.propiedad.titularidad_vigente,
                                      tipo=TipoMovimiento.INGRESO, es_cobro_alquiler=True, fecha=date(2026, 6, 1),
                                      concepto="x", monto=Decimal("1"), registrado_por=self.admin)
        otra = crear_propiedad(self.admin, self.duenio)
        contrato_ajeno = crear_contrato(otra, self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.cobro(contrato_ajeno, date(2026, 6, 1))

    def test_cobro_no_en_anticresis_ni_antes_del_inicio(self):
        anticresis = crear_contrato(self.propiedad, self.admin, modalidad=Modalidad.ANTICRESIS,
                                    monto_anticresis=Decimal("5000"), plazo_meses=6, fin=date(2026, 8, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.cobro(anticresis, date(2026, 3, 1))
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 9, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.cobro(contrato, date(2026, 8, 20))

    def test_cobro_atrasado_de_contrato_terminado(self):
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 4, 30))
        self.cobro(contrato, date(2026, 5, 10))

    def test_fecha_no_anterior_a_la_titularidad_vigente(self):
        cambiar_titular(self.propiedad, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 5, 10))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movimiento(date(2026, 5, 9))
        self.movimiento(date(2026, 5, 10))

    def test_movimiento_de_titular_anterior_no_se_modifica_ni_borra(self):
        m = self.movimiento(date(2026, 4, 1))
        cambiar_titular(self.propiedad, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 5, 10))
        m.concepto = "Otro"
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.delete()


class CierreTests(FinanzasBase):
    def test_periodo_cerrado_protege_movimientos_y_liquidaciones(self):
        m = self.movimiento(date(2026, 6, 15))
        self.cerrar(m.periodo)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movimiento(date(2026, 6, 20))
        m.monto = Decimal("50")
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.delete()
        # Mover un movimiento de un mes abierto a uno cerrado también se rechaza.
        abierto = self.movimiento(date(2026, 7, 1))
        abierto.fecha = date(2026, 6, 30)
        with self.assertRaises(IntegrityError), transaction.atomic():
            abierto.save()

    def test_periodo_cerrado_no_se_reabre(self):
        periodo = self.movimiento(date(2026, 6, 15)).periodo
        self.cerrar(periodo)
        periodo.cerrado_en = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            Periodo.objects.filter(pk=periodo.pk).update(cerrado_en=None, cerrado_por=None, ingresos_brutos=None,
                                                         egresos_operativos=None, comisiones=None, utilidad_neta=None)

    def test_mes_sin_cobros_se_cierra_sin_liquidacion(self):
        crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        self.cerrar(self.movimiento(date(2026, 6, 15)).periodo)

    def test_comision_pendiente_de_liquidar_impide_el_cierre(self):
        contrato = crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        periodo = self.cobro(contrato, date(2026, 6, 5)).periodo
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.cerrar(Periodo.objects.get(pk=periodo.pk))
        self.liquidar(contrato, periodo, "1000", "20")
        self.cerrar(Periodo.objects.get(pk=periodo.pk))

    def test_ejemplo_rf55_y_pendiente_de_recalculo(self):
        contrato = crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        periodo = self.cobro(contrato, date(2026, 6, 5)).periodo
        self.movimiento(date(2026, 6, 10), monto="150")  # reparación
        liquidacion = self.liquidar(contrato, periodo, "1000", "20")
        self.assertEqual(liquidacion.comision, Decimal("200.00"))
        # Un nuevo cobro deja la liquidación pendiente y bloquea el cierre.
        self.cobro(contrato, date(2026, 6, 20), monto="500")
        liquidacion.refresh_from_db()
        self.assertEqual(liquidacion.estado, EstadoLiquidacion.PENDIENTE_RECALCULO)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.cerrar(Periodo.objects.get(pk=periodo.pk))
        # Al recalcular se actualiza la misma liquidación.
        liquidacion.base, liquidacion.comision = Decimal("1500"), Decimal("300.00")
        liquidacion.estado = EstadoLiquidacion.VIGENTE
        liquidacion.save()
        self.cerrar(Periodo.objects.get(pk=periodo.pk))

    def test_comision_mal_calculada_rechazada(self):
        contrato = crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        periodo = self.cobro(contrato, date(2026, 6, 5)).periodo
        with self.assertRaises(IntegrityError), transaction.atomic():
            LiquidacionComision.objects.create(contrato=contrato, periodo=periodo, base=Decimal("1000"),
                                               porcentaje=Decimal("20"), comision=Decimal("150"), calculada_por=self.admin)

    def test_una_liquidacion_por_contrato_y_mes(self):
        contrato = crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        periodo = self.cobro(contrato, date(2026, 6, 5)).periodo
        self.liquidar(contrato, periodo, "1000", "20")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.liquidar(contrato, periodo, "1000", "20")

    def test_cambiar_porcentaje_deja_pendiente_en_periodos_abiertos(self):
        contrato = crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("20"))
        junio = self.cobro(contrato, date(2026, 6, 5)).periodo
        julio = self.cobro(contrato, date(2026, 7, 5)).periodo
        cerrada = self.liquidar(contrato, junio, "1000", "20")
        abierta = self.liquidar(contrato, julio, "1000", "20")
        self.cerrar(Periodo.objects.get(pk=junio.pk))
        contrato.porcentaje_comision = Decimal("25")
        contrato.save()
        cerrada.refresh_from_db()
        abierta.refresh_from_db()
        self.assertEqual(cerrada.estado, EstadoLiquidacion.VIGENTE)
        self.assertEqual(abierta.estado, EstadoLiquidacion.PENDIENTE_RECALCULO)

    def test_liquidacion_solo_para_administrador_externo(self):
        contrato = crear_contrato(self.propiedad, self.admin)
        periodo = self.cobro(contrato, date(2026, 6, 5)).periodo
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.liquidar(contrato, periodo, "1000", "20")
