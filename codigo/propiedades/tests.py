from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction

from comun.pruebas import PruebaBase, cambiar_titular, crear_propiedad, crear_usuario, momento
from inventario.models import Inventario
from propiedades.models import Propiedad, Titularidad, TipoPropiedad
from usuarios.models import Rol


class CodigoPropiedadTests(PruebaBase):
    def test_codigo_por_tipo_y_correlativo(self):
        a = crear_propiedad(self.admin, self.duenio, TipoPropiedad.CASA)
        b = crear_propiedad(self.admin, self.duenio, TipoPropiedad.DEPARTAMENTO)
        c = crear_propiedad(self.admin, self.duenio, TipoPropiedad.CASA)
        d = crear_propiedad(self.admin, self.duenio, TipoPropiedad.LOCAL_COMERCIAL)
        codigos = [p.codigo for p in (a, b, c, d)]
        self.assertTrue(codigos[0].startswith("CAS-") and codigos[2].startswith("CAS-"))
        self.assertTrue(codigos[1].startswith("DEP-") and codigos[3].startswith("LOC-"))
        self.assertEqual(int(codigos[2][4:]), int(codigos[0][4:]) + 1)
        self.assertEqual(len(codigos[0]), 7)

    def test_codigo_y_tipo_no_se_modifican(self):
        p = crear_propiedad(self.admin, self.duenio)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Propiedad.objects.filter(pk=p.pk).update(codigo="DEP-999")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Propiedad.objects.filter(pk=p.pk).update(tipo=TipoPropiedad.CASA)
        Propiedad.objects.filter(pk=p.pk).update(direccion="Nueva dirección")

    def test_identificador_obligatorio_si_es_unidad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Propiedad.objects.create(tipo=TipoPropiedad.DEPARTAMENTO, direccion="X", es_unidad=True,
                                     identificador_unidad="", superficie_m2=Decimal("1"), valor_adquisicion=0,
                                     anio_adquisicion=2020, registrado_por=self.admin)

    def test_superficie_mayor_que_cero(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Propiedad.objects.create(tipo=TipoPropiedad.CASA, direccion="X", superficie_m2=Decimal("0"),
                                     valor_adquisicion=0, anio_adquisicion=2020, registrado_por=self.admin)


class TitularidadTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.propiedad = crear_propiedad(self.admin, self.duenio)

    def test_un_solo_titular_vigente(self):
        otro = crear_usuario(Rol.PROPIETARIO)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Titularidad.objects.create(propiedad=self.propiedad, propietario=otro, inicio=momento(2026, 3, 1),
                                       fecha_efectiva=date(2026, 3, 1), registrado_por=self.admin)

    def test_cambio_de_titular_conserva_la_propiedad_y_el_codigo(self):
        codigo = self.propiedad.codigo
        otro = crear_usuario(Rol.PROPIETARIO)
        cambiar_titular(self.propiedad, otro, self.admin, momento(2026, 3, 1))
        self.propiedad.refresh_from_db()
        self.assertEqual(self.propiedad.codigo, codigo)
        self.assertEqual(self.propiedad.titularidad_vigente.propietario, otro)
        self.assertEqual(self.propiedad.titularidades.count(), 2)

    def test_titularidades_sin_solapes(self):
        otro = crear_usuario(Rol.PROPIETARIO)
        cambiar_titular(self.propiedad, otro, self.admin, momento(2026, 3, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Titularidad.objects.create(propiedad=self.propiedad, propietario=otro, inicio=momento(2026, 2, 1),
                                       fin=momento(2026, 2, 15), fecha_efectiva=date(2026, 2, 1),
                                       registrado_por=self.admin)

    def test_el_titular_debe_ser_propietario(self):
        contador = crear_usuario(Rol.CONTADOR)
        otra = crear_propiedad(self.admin, self.duenio)
        with self.assertRaises(IntegrityError), transaction.atomic():
            cambiar_titular(otra, contador, self.admin, momento(2026, 3, 1))

    def test_un_inventario_por_propiedad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Inventario.objects.create(propiedad=self.propiedad)

    def test_eliminar_propiedad_registrada_por_error(self):
        # RF-12: solo datos de alta, titularidad inicial e inventario pendiente.
        self.propiedad.delete()
        self.assertFalse(Propiedad.objects.filter(pk=self.propiedad.pk).exists())
