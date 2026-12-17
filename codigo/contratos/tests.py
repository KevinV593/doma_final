from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, crear_version, momento
from contratos.models import AdministradorExterno, Contrato, Inquilino, Modalidad, TipoContraparte
from usuarios.models import Rol


class ContraparteTests(PruebaBase):
    def test_mismo_nombre_normalizado_se_reutiliza(self):
        a, creado_a = Inquilino.obtener_o_crear("Juan  Pérez")
        b, creado_b = Inquilino.obtener_o_crear("juan perez")
        self.assertTrue(creado_a)
        self.assertFalse(creado_b)
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(a.nombre, "Juan Pérez")

    def test_duplicado_rechazado_por_la_base(self):
        Inquilino.objects.create(nombre="María López")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Inquilino.objects.bulk_create([Inquilino(nombre="MARIA   LOPEZ", nombre_normalizado="otro")])

    def test_mismo_nombre_en_tablas_distintas(self):
        Inquilino.obtener_o_crear("Ana Ruiz")
        _, creado = AdministradorExterno.obtener_o_crear("Ana Ruiz")
        self.assertTrue(creado)


class ContratoTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.propiedad = crear_propiedad(self.admin, self.duenio)

    def test_contratos_de_la_misma_propiedad_no_se_superponen(self):
        crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 7, 31))
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, inicio=date(2026, 7, 31))
        crear_contrato(self.propiedad, self.admin, inicio=date(2026, 8, 1))

    def test_contrato_sin_fin_bloquea_los_siguientes(self):
        crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, inicio=date(2027, 1, 1))

    def test_fin_no_anterior_al_inicio(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 1, 31))

    def test_contraparte_coherente_con_el_tipo(self):
        inquilino = Inquilino.obtener_o_crear("Pedro")[0]
        with self.assertRaises(IntegrityError), transaction.atomic():
            Contrato.objects.create(propiedad=self.propiedad, titularidad=self.propiedad.titularidad_vigente,
                                    modalidad=Modalidad.RENTA_TEMPORAL, tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO,
                                    inquilino=inquilino, fecha_inicio=date(2026, 2, 1), registrado_por=self.admin)

    def test_contraparte_segun_modalidad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, modalidad=Modalidad.RENTA_TEMPORAL)
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, externo=True, modalidad=Modalidad.RENTA_FIJA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, externo=True, modalidad=Modalidad.ANTICRESIS,
                           monto_anticresis=Decimal("10000"), plazo_meses=12, fin=date(2027, 2, 1))
        crear_contrato(self.propiedad, self.admin, externo=True, modalidad=Modalidad.RENTA_TEMPORAL)

    def test_comision_segun_modalidad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Contrato.objects.create(propiedad=self.propiedad, titularidad=self.propiedad.titularidad_vigente,
                                    modalidad=Modalidad.RENTA_TEMPORAL, tipo_contraparte=TipoContraparte.ADMINISTRADOR_EXTERNO,
                                    administrador_externo=AdministradorExterno.obtener_o_crear("Gestora")[0],
                                    fecha_inicio=date(2026, 2, 1), registrado_por=self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, porcentaje_comision=Decimal("20"))

    def test_porcentaje_solo_con_administrador_externo_y_valores_permitidos(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, porcentaje_comision=Decimal("20"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("22"))
        crear_contrato(self.propiedad, self.admin, externo=True, porcentaje=Decimal("25"))

    def test_anticresis_exige_monto_plazo_y_fin(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_contrato(self.propiedad, self.admin, modalidad=Modalidad.ANTICRESIS, monto_anticresis=Decimal("10000"))
        crear_contrato(self.propiedad, self.admin, modalidad=Modalidad.ANTICRESIS, monto_anticresis=Decimal("10000"),
                       plazo_meses=12, fin=date(2027, 2, 1))

    def test_versiones_en_orden_y_renovacion_actualiza_fin(self):
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1), fin=date(2026, 12, 31))
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_version(contrato, self.admin, numero=3, fecha_efectiva=date(2026, 6, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_version(contrato, self.admin, numero=2, fecha_efectiva=date(2026, 1, 15))
        crear_version(contrato, self.admin, numero=2, fecha_efectiva=date(2026, 12, 1), fecha_fin=date(2027, 12, 31))
        contrato.refresh_from_db()
        self.assertEqual(contrato.fecha_fin, date(2027, 12, 31))

    def test_primera_version_en_el_inicio(self):
        contrato = Contrato.objects.create(
            propiedad=self.propiedad, titularidad=self.propiedad.titularidad_vigente, modalidad=Modalidad.RENTA_FIJA,
            tipo_contraparte=TipoContraparte.INQUILINO, inquilino=Inquilino.obtener_o_crear("Luis")[0],
            fecha_inicio=date(2026, 2, 1), registrado_por=self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_version(contrato, self.admin, numero=1, fecha_efectiva=date(2026, 2, 2))

    def test_contrato_de_titular_anterior_se_puede_terminar(self):
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1))
        cambiar_titular(self.propiedad, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 5, 1))
        contrato.fecha_fin = date(2026, 6, 30)
        contrato.terminado_en = momento(2026, 6, 30)
        contrato.terminado_por = self.admin
        contrato.save()

    def test_version_de_titular_anterior_no_se_modifica(self):
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1))
        cambiar_titular(self.propiedad, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 5, 1))
        version = contrato.versiones.get()
        version.documento_nombre = "otro.pdf"
        with self.assertRaises(IntegrityError), transaction.atomic():
            version.save()
        # Una nueva versión del titular vigente sí se registra.
        crear_version(contrato, self.admin, numero=2, fecha_efectiva=date(2026, 6, 1))
