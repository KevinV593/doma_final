from datetime import date
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, crear_version, momento
from inventario.models import Afecta, Bien, EstadoConservacion, EstadoIncidencia, Incidencia, Zona
from usuarios.models import Rol


class InventarioTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.propiedad = crear_propiedad(self.admin, self.duenio)
        self.inventario = self.propiedad.inventario

    def bien(self, inventario=None, zona=None, **extra):
        datos = dict(inventario=inventario or self.inventario, zona=zona, nombre="Sofá", cantidad=1,
                     estado_conservacion=EstadoConservacion.BUENO, valor_unitario=Decimal("300"))
        datos.update(extra)
        return Bien.objects.create(**datos)

    def test_bien_sin_zona_y_atributos(self):
        b = self.bien(atributos={"Material": "madera"})
        self.assertIsNone(b.zona)
        self.assertEqual(b.valor_total, Decimal("300"))

    def test_cantidad_mayor_que_cero(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.bien(cantidad=0)

    def test_atributos_deben_ser_objeto(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.bien(atributos=["madera"])

    def test_nombre_de_zona_unico_sin_mayusculas(self):
        Zona.objects.create(inventario=self.inventario, nombre="Sala")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Zona.objects.create(inventario=self.inventario, nombre="sala")

    def test_borrar_zona_deja_los_bienes_sin_zona(self):
        zona = Zona.objects.create(inventario=self.inventario, nombre="Sala")
        b = self.bien(zona=zona)
        with connection.cursor() as cursor:  # borrado directo en SQL, sin pasar por Django
            cursor.execute("DELETE FROM inventario_zona WHERE id = %s", [zona.pk])
        b.refresh_from_db()
        self.assertIsNone(b.zona_id)
        self.assertEqual(b.valor_unitario, Decimal("300"))

    def test_zona_de_otro_inventario_rechazada(self):
        otra = crear_propiedad(self.admin, self.duenio)
        zona_ajena = Zona.objects.create(inventario=otra.inventario, nombre="Sala")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.bien(zona=zona_ajena)


class IncidenciaTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.propiedad = crear_propiedad(self.admin, self.duenio)
        self.bien = Bien.objects.create(inventario=self.propiedad.inventario, nombre="Refrigeradora", cantidad=1,
                                        estado_conservacion=EstadoConservacion.NUEVO, valor_unitario=Decimal("800"))

    def incidencia(self, fecha, bien=None, propiedad=None):
        propiedad = propiedad or self.propiedad
        return Incidencia.objects.create(
            propiedad=propiedad, titularidad=propiedad.titularidad_vigente, fecha_ocurrencia=fecha,
            descripcion="Daño", afecta=Afecta.BIEN if bien else Afecta.INMUEBLE, bien=bien, registrado_por=self.admin)

    def test_version_asignada_segun_la_fecha(self):
        contrato = crear_contrato(self.propiedad, self.admin, inicio=date(2026, 2, 1))
        v2 = crear_version(contrato, self.admin, numero=2, fecha_efectiva=date(2026, 6, 1))
        sin_contrato = self.incidencia(date(2026, 1, 15))
        en_v1 = self.incidencia(date(2026, 3, 10), bien=self.bien)
        en_v2 = self.incidencia(date(2026, 7, 1))
        self.assertIsNone(sin_contrato.__class__.objects.get(pk=sin_contrato.pk).version_contrato)
        self.assertEqual(Incidencia.objects.get(pk=en_v1.pk).version_contrato.numero, 1)
        self.assertEqual(Incidencia.objects.get(pk=en_v2.pk).version_contrato_id, v2.pk)
        # Al corregir la fecha se actualiza la versión asociada (RF-46).
        en_v1.fecha_ocurrencia = date(2026, 6, 15)
        en_v1.save()
        self.assertEqual(Incidencia.objects.get(pk=en_v1.pk).version_contrato_id, v2.pk)

    def test_bien_de_otra_propiedad_rechazado(self):
        otra = crear_propiedad(self.admin, self.duenio)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.incidencia(date(2026, 3, 1), bien=self.bien, propiedad=otra)

    def test_bien_con_incidencias_no_se_borra(self):
        self.incidencia(date(2026, 3, 1), bien=self.bien)
        with self.assertRaises(ProtectedError):
            self.bien.delete()
        self.bien.retirado_en = timezone.now()
        self.bien.retirado_por = self.admin
        self.bien.save()
        self.assertFalse(Bien.objects.actuales().filter(pk=self.bien.pk).exists())

    def test_anulacion_exige_motivo_quien_y_cuando(self):
        inc = self.incidencia(date(2026, 3, 1))
        inc.estado = EstadoIncidencia.ANULADA
        with self.assertRaises(IntegrityError), transaction.atomic():
            inc.save()
        inc.motivo_anulacion = "Duplicada"
        inc.anulada_por = self.admin
        inc.anulada_en = timezone.now()
        inc.save()

    def test_incidencia_de_titular_anterior_no_se_modifica(self):
        inc = self.incidencia(date(2026, 3, 1))
        cambiar_titular(self.propiedad, crear_usuario(Rol.PROPIETARIO), self.admin, momento(2026, 5, 1))
        inc.descripcion = "Cambio"
        with self.assertRaises(IntegrityError), transaction.atomic():
            inc.save()
