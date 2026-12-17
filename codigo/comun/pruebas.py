"""Datos de apoyo para las pruebas de reglas de la base de datos."""
import hashlib
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.db import transaction

from contratos.models import AdministradorExterno, Contrato, Entrega, Inquilino, Modalidad, TipoContraparte, VersionContrato
from inventario.models import Inventario
from propiedades.models import Propiedad, Titularidad, TipoPropiedad
from usuarios.models import Rol, Usuario

ZONA = ZoneInfo("America/Guayaquil")
_contador = {"n": 0}


def momento(anio, mes, dia, hora=9):
    return datetime(anio, mes, dia, hora, tzinfo=ZONA)


def crear_usuario(rol=Rol.PROPIETARIO):
    _contador["n"] += 1
    n = _contador["n"]
    return Usuario.objects.create_user(
        cedula=f"{1700000000 + n}",
        password="clave-de-prueba-123",
        email=f"usuario{n}@ejemplo.test",
        first_name="Nombre",
        last_name=f"Apellido {n}",
        rol=rol,
    )


def crear_propiedad(admin, propietario, tipo=TipoPropiedad.DEPARTAMENTO, desde=date(2026, 1, 1)):
    """Alta de propiedad + titularidad inicial + inventario, en una sola operación (RF-06, RF-07)."""
    with transaction.atomic():
        propiedad = Propiedad.objects.create(
            tipo=tipo,
            direccion="Av. Amazonas N24",
            es_unidad=tipo != TipoPropiedad.CASA,
            identificador_unidad="" if tipo == TipoPropiedad.CASA else "4B",
            superficie_m2=Decimal("85.50"),
            valor_adquisicion=Decimal("95000.00"),
            anio_adquisicion=2020,
            registrado_por=admin,
        )
        Titularidad.objects.create(
            propiedad=propiedad,
            propietario=propietario,
            inicio=momento(desde.year, desde.month, desde.day),
            fecha_efectiva=desde,
            registrado_por=admin,
        )
        Inventario.objects.create(propiedad=propiedad)
    return propiedad


def cambiar_titular(propiedad, nuevo, admin, cuando):
    """Cambio de titularidad inmediato en una sola operación (RF-15)."""
    with transaction.atomic():
        actual = propiedad.titularidad_vigente
        actual.fin = cuando
        actual.save()
        return Titularidad.objects.create(
            propiedad=propiedad,
            propietario=nuevo,
            inicio=cuando,
            fecha_efectiva=cuando.astimezone(ZONA).date(),
            registrado_por=admin,
        )


def crear_contrato(propiedad, admin, inicio=date(2026, 2, 1), fin=None, externo=False,
                   modalidad=None, porcentaje=None, nombre="Juan Pérez", **extra):
    if modalidad is None:
        modalidad = Modalidad.RENTA_TEMPORAL if externo else Modalidad.RENTA_FIJA
    if porcentaje is None and modalidad == Modalidad.RENTA_TEMPORAL:
        porcentaje = 20  # La renta temporal siempre lleva comisión.
    with transaction.atomic():
        datos = dict(
            propiedad=propiedad,
            titularidad=propiedad.titularidad_vigente,
            modalidad=modalidad,
            fecha_inicio=inicio,
            fecha_fin=fin,
            registrado_por=admin,
            **extra,
        )
        if externo:
            datos["tipo_contraparte"] = TipoContraparte.ADMINISTRADOR_EXTERNO
            datos["administrador_externo"] = AdministradorExterno.obtener_o_crear(nombre)[0]
            datos["porcentaje_comision"] = porcentaje
        else:
            datos["tipo_contraparte"] = TipoContraparte.INQUILINO
            datos["inquilino"] = Inquilino.obtener_o_crear(nombre)[0]
        contrato = Contrato.objects.create(**datos)
        crear_version(contrato, admin, numero=1, fecha_efectiva=inicio)
    return contrato


def crear_version(contrato, admin, numero, fecha_efectiva, fecha_fin=None, entrega=Entrega.SIN_ENTREGA):
    contenido = b"%PDF-1.4 contrato de prueba"
    version = VersionContrato(
        contrato=contrato,
        titularidad=contrato.propiedad.titularidad_vigente,
        numero=numero,
        fecha_efectiva=fecha_efectiva,
        fecha_fin=fecha_fin,
        documento_nombre=f"contrato_v{numero}.pdf",
        sha256=hashlib.sha256(contenido).hexdigest(),
        entrega=entrega,
        registrado_por=admin,
    )
    version.documento.save(f"contrato_v{numero}.pdf", ContentFile(contenido), save=False)
    version.save()
    return version


import shutil
import tempfile

from django.test import TestCase, override_settings


class PruebaBase(TestCase):
    """Guarda los PDF de prueba en una carpeta temporal."""

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def setUp(self):
        self.admin = crear_usuario(Rol.ADMINISTRADOR)
        self.duenio = crear_usuario(Rol.PROPIETARIO)
