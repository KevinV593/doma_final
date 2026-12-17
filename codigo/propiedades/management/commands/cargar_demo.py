"""Datos de demostración: 10 propiedades que muestran las funciones del sistema.

    python manage.py cargar_demo [--admin CEDULA]

Todo se crea en una sola transacción y respeta las reglas de la base (titularidad vigente, contratos sin
superposición, meses cerrados, comisiones). Si los datos ya existen, el comando avisa y no hace nada.
No modifica ni borra usuarios o registros que ya estén en la base.
"""
import hashlib
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, ImageDraw

from contratos.models import (
    AdministradorExterno, Contrato, Entrega, Inquilino, Modalidad, TipoContraparte, VersionContrato,
    tipo_contraparte_de,
)
from contratos.servicios import sumar_meses
from finanzas.comisiones import cerrar_periodo, guardar_liquidacion
from finanzas.models import Movimiento, TipoMovimiento
from inventario.incidencias import anular_incidencia
from inventario.models import Afecta, Bien, EstadoConservacion, EstadoInventario, Incidencia, Inventario, Responsable, Zona
from inventario.servicios import guardar_bien, retirar_bien
from propiedades.models import EstadoPropiedad, Propiedad, Titularidad, TipoPropiedad
from propiedades.servicios import dar_de_baja
from usuarios.models import Rol, Usuario

ZONA = ZoneInfo("America/Guayaquil")
CLAVE_DEMO = "Demo2026!"
MARCA = "0999000001"  # cédula de la primera propietaria de demostración

PROPIETARIOS = {
    "laura": ("0999000001", "Laura", "Gómez Herrera"),
    "roberto": ("0999000002", "Roberto", "Cevallos Mora"),
    "andrea": ("0999000003", "Andrea", "Paredes Lima"),
    "diego": ("0999000004", "Diego", "Salazar Ruiz"),
}
PENDIENTE = ("0999000005", "Mateo", "Andrade Vega")

COLORES = {"Sala": (122, 80, 170), "Cocina": (214, 133, 63), "Dormitorio principal": (63, 123, 191),
           "Comedor": (90, 150, 110), "Área de atención": (160, 90, 120), "Bodega": (120, 120, 130)}


def momento(d, hora=9):
    return datetime(d.year, d.month, d.day, hora, tzinfo=ZONA)


def pdf(titulo):
    """PDF mínimo válido para los contratos de demostración."""
    texto = titulo.replace("(", "[").replace(")", "]")
    contenido = f"BT /F1 18 Tf 72 720 Td ({texto}) Tj ET".encode("latin-1", "replace")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    salida, posiciones = io.BytesIO(), []
    salida.write(b"%PDF-1.4\n")
    for i, objeto in enumerate(objetos, 1):
        posiciones.append(salida.tell())
        salida.write(b"%d 0 obj\n" % i + objeto + b"\nendobj\n")
    xref = salida.tell()
    salida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1))
    for p in posiciones:
        salida.write(b"%010d 00000 n \n" % p)
    salida.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref))
    return salida.getvalue()


def foto(nombre, zona):
    """Imagen sencilla con el nombre del bien, para mostrar la función de fotografía."""
    color = COLORES.get(zona, (110, 90, 160))
    imagen = Image.new("RGB", (800, 600), color)
    dibujo = ImageDraw.Draw(imagen)
    dibujo.rectangle([40, 40, 760, 560], outline=(255, 255, 255), width=6)
    dibujo.text((80, 270), nombre, fill=(255, 255, 255), font_size=56)
    dibujo.text((80, 350), f"{zona} · foto de demostración", fill=(240, 240, 240), font_size=28)
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=82)
    return ContentFile(salida.getvalue())


class Command(BaseCommand):
    help = "Carga 10 propiedades de demostración con contratos, inventario, incidencias, movimientos y comisiones."

    def add_arguments(self, parser):
        parser.add_argument("--admin", help="Cédula del Administrador que figura como responsable de los registros.")

    def handle(self, *args, **opciones):
        if Usuario.objects.filter(cedula=MARCA).exists():
            self.stdout.write(self.style.WARNING("Los datos de demostración ya están cargados. No se hizo ningún cambio."))
            return
        ocupadas = Usuario.objects.filter(cedula__in=[c for c, *_ in [*PROPIETARIOS.values(), PENDIENTE]])
        if ocupadas.exists():
            raise CommandError(f"Ya existen usuarios con cédulas de demostración: {', '.join(ocupadas.values_list('cedula', flat=True))}.")
        self.admin = self._admin(opciones.get("admin"))
        self.hoy = date.today()
        with transaction.atomic():
            self._cargar()
        self._resumen()

    # ----------------------------------------------------------------- apoyo
    def _admin(self, cedula):
        administradores = Usuario.objects.filter(rol=Rol.ADMINISTRADOR, is_active=True)
        if cedula:
            admin = administradores.filter(cedula=cedula).first()
            if not admin:
                raise CommandError(f"No hay un Administrador activo con la cédula {cedula}.")
            return admin
        admin = administradores.order_by("-is_superuser", "pk").first()
        if not admin:
            raise CommandError("Crea primero un Administrador (python manage.py createsuperuser).")
        return admin

    def _usuario(self, cedula, nombre, apellido, activo=True):
        usuario = Usuario.objects.create_user(
            cedula=cedula, password=CLAVE_DEMO, email=f"{nombre.lower()}.{cedula[-2:]}@demo.doma.test",
            first_name=nombre, last_name=apellido, rol=Rol.PROPIETARIO,
        )
        if not activo:
            usuario.is_active = False
            usuario.save(update_fields=["is_active"])
        return usuario

    def _propiedad(self, titular, tipo, direccion, unidad, m2, valor, anio, desde=date(2025, 6, 1)):
        propiedad = Propiedad.objects.create(
            tipo=tipo, direccion=direccion, es_unidad=bool(unidad), identificador_unidad=unidad,
            superficie_m2=Decimal(m2), valor_adquisicion=Decimal(valor), anio_adquisicion=anio,
            registrado_por=self.admin,
        )
        propiedad.refresh_from_db(fields=["codigo"])
        Titularidad.objects.create(propiedad=propiedad, propietario=titular, inicio=momento(desde), fecha_efectiva=desde,
                                   registrado_por=self.admin)
        Inventario.objects.create(propiedad=propiedad)
        self.creadas.append(propiedad)
        return propiedad

    def _version(self, contrato, numero, efectiva, fin, entrega=Entrega.SIN_ENTREGA):
        propiedad = contrato.propiedad
        nombre = f"contrato_{propiedad.codigo}_v{numero}.pdf"
        contenido = pdf(f"Contrato {propiedad.codigo} - version {numero} (demostracion)")
        version = VersionContrato(
            contrato=contrato, titularidad=propiedad.titularidad_vigente, numero=numero, fecha_efectiva=efectiva,
            fecha_fin=fin, documento_nombre=nombre, sha256=hashlib.sha256(contenido).hexdigest(), entrega=entrega,
            inventario_pendiente=propiedad.inventario.estado == EstadoInventario.PENDIENTE_REVISION,
            registrado_por=self.admin,
        )
        version.documento.save(nombre, ContentFile(contenido), save=False)
        version.save()
        return version

    def _contrato(self, propiedad, modalidad, contraparte, inicio, fin=None, comision=None, anticresis=None,
                  entrega=Entrega.SIN_ENTREGA):
        tipo = tipo_contraparte_de(modalidad)
        contrato = Contrato(propiedad=propiedad, titularidad=propiedad.titularidad_vigente, modalidad=modalidad,
                            tipo_contraparte=tipo, porcentaje_comision=comision, fecha_inicio=inicio, fecha_fin=fin,
                            registrado_por=self.admin)
        if anticresis:
            contrato.monto_anticresis, contrato.plazo_meses = Decimal(anticresis[0]), anticresis[1]
            contrato.fecha_fin = sumar_meses(inicio, anticresis[1])
        if tipo == TipoContraparte.INQUILINO:
            contrato.inquilino = Inquilino.obtener_o_crear(contraparte)[0]
        else:
            contrato.administrador_externo = AdministradorExterno.obtener_o_crear(contraparte)[0]
        contrato.save()
        self._version(contrato, 1, inicio, contrato.fecha_fin, entrega)
        return contrato

    def _bienes(self, propiedad, lista):
        inventario = propiedad.inventario
        bienes = {}
        for zona, nombre, cantidad, estado, valor, con_foto in lista:
            bien = Bien(inventario=inventario, nombre=nombre, cantidad=cantidad, estado_conservacion=estado,
                        valor_unitario=Decimal(valor))
            existente = inventario.zonas.filter(nombre=zona).first()
            if existente:
                bien.zona = existente
            guardar_bien(bien, self.admin, zona_nueva="" if existente else zona,
                         fotografia=foto(nombre, zona) if con_foto else None,
                         nombre_fotografia=f"{propiedad.codigo}_{nombre.lower().replace(' ', '_')}.jpg")
            bienes[nombre] = bien
        return bienes

    def _mov(self, propiedad, fecha, concepto, monto, tipo=TipoMovimiento.INGRESO, contrato=None, incidencia=None):
        return Movimiento.objects.create(
            propiedad=propiedad, titularidad=propiedad.titularidad_vigente, tipo=tipo, fecha=fecha, concepto=concepto,
            monto=Decimal(monto), es_cobro_alquiler=contrato is not None, contrato=contrato, incidencia=incidencia,
            registrado_por=self.admin,
        )

    def _cobros(self, propiedad, contrato, monto, meses, dia=5):
        for mes in meses:
            self._mov(propiedad, date(2026, mes, dia), f"Alquiler de {NOMBRES_MES[mes]}", monto, contrato=contrato)

    def _incidencia(self, propiedad, fecha, descripcion, bien=None, responsable="", monto=None):
        return Incidencia.objects.create(
            propiedad=propiedad, titularidad=propiedad.titularidad_vigente, fecha_ocurrencia=fecha,
            descripcion=descripcion, afecta=Afecta.BIEN if bien else Afecta.INMUEBLE, bien=bien,
            responsable=responsable, monto_danio=Decimal(monto) if monto else None, registrado_por=self.admin,
        )

    def _cerrar(self, propiedad, meses):
        for mes in meses:
            cerrar_periodo(propiedad, date(2026, mes, 1), self.admin)

    # -------------------------------------------------------------- escenarios
    def _cargar(self):
        self.creadas = []
        p = {k: self._usuario(*datos) for k, datos in PROPIETARIOS.items()}
        self._usuario(*PENDIENTE, activo=False)
        B, R, N = EstadoConservacion.BUENO, EstadoConservacion.REGULAR, EstadoConservacion.NUEVO

        # 1. Renta fija vigente: el caso ideal, con inventario completo y cobros al día.
        p1 = self._propiedad(p["laura"], TipoPropiedad.DEPARTAMENTO, "Av. República de El Salvador N34-127, Edificio Torre Azul",
                             "8A", "96.40", "128000", 2021)
        self._bienes(p1, [
            ("Sala", "Sofá de tres puestos", 1, B, "650", True), ("Sala", "Televisor 55 pulgadas", 1, N, "720", True),
            ("Cocina", "Refrigeradora", 1, B, "890", True), ("Cocina", "Cocina de inducción", 1, N, "540", True),
            ("Dormitorio principal", "Cama de dos plazas", 1, B, "480", True),
            ("Dormitorio principal", "Velador", 2, B, "85", False),
        ])
        c1 = self._contrato(p1, Modalidad.RENTA_FIJA, "Camila Valencia", date(2026, 3, 1), date(2027, 2, 28),
                            entrega=Entrega.CON_ENTREGA)
        self._cobros(p1, c1, "850", range(7, 13))
        for mes in range(7, 13):
            self._mov(p1, date(2026, mes, 12), f"Alícuota de {NOMBRES_MES[mes]}", "95", TipoMovimiento.EGRESO)
        self._mov(p1, date(2026, 9, 20), "Mantenimiento de calefón", "60", TipoMovimiento.EGRESO)

        # 2. Renta temporal con administrador externo al 25 %: comisiones liquidadas y meses cerrados.
        p2 = self._propiedad(p["laura"], TipoPropiedad.DEPARTAMENTO, "Calle La Ronda Oe3-45, Centro Histórico", "3B",
                             "58.00", "89000", 2019)
        self._bienes(p2, [
            ("Sala", "Sofá cama", 1, B, "420", True), ("Cocina", "Microondas", 1, B, "130", True),
            ("Dormitorio principal", "Cama de plaza y media", 1, N, "390", True),
        ])
        c2 = self._contrato(p2, Modalidad.RENTA_TEMPORAL, "Gestora Andina", date(2026, 6, 1), date(2027, 5, 31), comision=25)
        for mes, monto in zip(range(7, 13), ["1240", "1380", "980", "1120", "1450", "760"]):
            self._mov(p2, date(2026, mes, 28), f"Liquidación de huéspedes de {NOMBRES_MES[mes]}", monto, contrato=c2)
        self._mov(p2, date(2026, 8, 10), "Limpieza profunda", "45", TipoMovimiento.EGRESO)

        # 3. Anticresis: monto inicial y plazo; la fecha de fin la calcula el sistema.
        p3 = self._propiedad(p["laura"], TipoPropiedad.CASA, "Pasaje Los Cedros E8-21, Conocoto", "", "180.00", "165000", 2018)
        self._contrato(p3, Modalidad.ANTICRESIS, "Familia Ortiz Benítez", date(2026, 4, 1), anticresis=("25000", 24))
        self._mov(p3, date(2026, 10, 15), "Impuesto predial 2026", "210", TipoMovimiento.EGRESO)

        # 4. Local libre: tuvo un contrato que se terminó antes de tiempo (RF-57).
        p4 = self._propiedad(p["laura"], TipoPropiedad.LOCAL_COMERCIAL, "Av. 10 de Agosto N21-55", "Local 2", "42.00",
                             "70000", 2020)
        c4 = self._contrato(p4, Modalidad.RENTA_FIJA, "Panadería Don Lucho", date(2026, 1, 1), date(2026, 12, 31))
        self._cobros(p4, c4, "600", range(7, 10))
        c4.fecha_fin, c4.terminado_en, c4.terminado_por = date(2026, 9, 30), momento(date(2026, 9, 30), 17), self.admin
        c4.save(update_fields=["fecha_fin", "terminado_en", "terminado_por"])
        Inventario.objects.filter(propiedad=p4).update(estado=EstadoInventario.SIN_BIENES)

        # 5. Renta fija con renovación: la versión 2 extiende la fecha de fin y entrega los bienes.
        p5 = self._propiedad(p["roberto"], TipoPropiedad.DEPARTAMENTO, "Av. González Suárez N27-142, Edificio Mirador",
                             "11C", "120.00", "175000", 2022)
        c5 = self._contrato(p5, Modalidad.RENTA_FIJA, "Martín Aguirre", date(2026, 1, 1), date(2026, 12, 31))
        self._bienes(p5, [
            ("Comedor", "Juego de comedor de seis puestos", 1, B, "780", True),
            ("Sala", "Mueble modular", 1, R, "350", False), ("Cocina", "Lavavajillas", 1, N, "610", True),
        ])
        self._version(c5, 2, date(2026, 12, 1), date(2027, 12, 31), Entrega.CON_ENTREGA)
        self._cobros(p5, c5, "1150", range(7, 13), dia=3)

        # 6. Renta temporal al 20 % con incidencias pagadas por el inquilino (ingreso) y por el propietario (egreso).
        p6 = self._propiedad(p["roberto"], TipoPropiedad.CASA, "Vía a Nayón, Conjunto Bosques del Valle, casa 14", "",
                             "210.00", "240000", 2023)
        b6 = self._bienes(p6, [
            ("Sala", "Mesa de centro de vidrio", 1, B, "260", True), ("Cocina", "Horno eléctrico", 1, B, "320", True),
            ("Dormitorio principal", "Colchón ortopédico", 2, N, "410", True),
        ])
        c6 = self._contrato(p6, Modalidad.RENTA_TEMPORAL, "Quito Stays", date(2026, 5, 1), date(2027, 4, 30), comision=20)
        for mes, monto in zip(range(7, 13), ["2100", "2450", "1980", "2230", "2600", "1350"]):
            self._mov(p6, date(2026, mes, 27), f"Liquidación de huéspedes de {NOMBRES_MES[mes]}", monto, contrato=c6)
        i6a = self._incidencia(p6, date(2026, 11, 8), "Vidrio de la mesa de centro roto por un huésped.",
                               bien=b6["Mesa de centro de vidrio"], responsable=Responsable.INQUILINO, monto="180")
        self._mov(p6, date(2026, 11, 20), "Reposición de vidrio cobrada al inquilino", "180", incidencia=i6a)
        i6b = self._incidencia(p6, date(2026, 11, 15), "Filtración en el techo del baño por lluvias.",
                               responsable=Responsable.PROPIETARIO, monto="350")
        self._mov(p6, date(2026, 11, 25), "Impermeabilización del techo del baño", "350", TipoMovimiento.EGRESO,
                  incidencia=i6b)

        # 7. Contrato programado: empieza en 2027 y el inventario sigue pendiente de revisión.
        p7 = self._propiedad(p["roberto"], TipoPropiedad.LOCAL_COMERCIAL, "Centro Comercial El Bosque, planta baja", "Local 17",
                             "35.50", "92000", 2024)
        self._contrato(p7, Modalidad.RENTA_FIJA, "Óptica Visión Clara", date(2027, 1, 15), date(2028, 1, 14))

        # 8. Incidencia anulada, incidencia activa sin pagar y bien retirado que se conserva en el historial.
        p8 = self._propiedad(p["andrea"], TipoPropiedad.DEPARTAMENTO, "Av. Eloy Alfaro N40-12, Edificio Parque Real", "5D",
                             "78.00", "110000", 2020)
        b8 = self._bienes(p8, [
            ("Sala", "Lámpara de pie", 1, R, "75", True), ("Cocina", "Licuadora", 1, B, "60", False),
            ("Cocina", "Lavadora", 1, B, "520", True),
        ])
        c8 = self._contrato(p8, Modalidad.RENTA_FIJA, "Sofía Mena", date(2026, 2, 1), date(2027, 1, 31))
        self._cobros(p8, c8, "720", range(7, 13))
        anulada = self._incidencia(p8, date(2026, 9, 3), "Se reportó la lavadora sin funcionar.", bien=b8["Lavadora"])
        anular_incidencia(anulada, "Era un fusible del tablero; la lavadora funciona bien.", self.admin)
        self._incidencia(p8, date(2026, 10, 18), "Lámpara de pie con la base quebrada.", bien=b8["Lámpara de pie"],
                         responsable=Responsable.INQUILINO, monto="75")
        retirar_bien(b8["Lámpara de pie"], self.admin)

        # 9. Casa dada de baja: contrato finalizado y consulta histórica.
        p9 = self._propiedad(p["andrea"], TipoPropiedad.CASA, "Calle Los Pinos 230, Sangolquí", "", "150.00", "98000", 2015)
        c9 = self._contrato(p9, Modalidad.RENTA_FIJA, "Jorge Castillo", date(2025, 9, 1), date(2026, 8, 31))
        self._cobros(p9, c9, "540", range(7, 9))
        Inventario.objects.filter(propiedad=p9).update(estado=EstadoInventario.SIN_BIENES)

        # 10. Cambio de titular: era de Roberto y desde octubre es de Diego (el historial anterior queda protegido).
        p10 = self._propiedad(p["roberto"], TipoPropiedad.DEPARTAMENTO, "Av. Shyris N36-88, Edificio Portofino", "2A",
                              "88.00", "118000", 2017)
        c10a = self._contrato(p10, Modalidad.RENTA_FIJA, "Elena Rivas", date(2026, 1, 1), date(2026, 9, 30))
        self._cobros(p10, c10a, "780", range(7, 10))
        cambio = date(2026, 10, 1)
        vigente = p10.titularidad_vigente
        vigente.fin = momento(cambio, 8)
        vigente.save(update_fields=["fin"])
        Titularidad.objects.create(propiedad=p10, propietario=p["diego"], inicio=momento(cambio, 8), fecha_efectiva=cambio,
                                   registrado_por=self.admin)
        c10b = self._contrato(p10, Modalidad.RENTA_FIJA, "Tomás Herrera", date(2026, 10, 15), date(2027, 10, 14))
        self._cobros(p10, c10b, "820", range(11, 13), dia=15)

        # Comisiones: julio a octubre liquidadas en ambas rentas temporales; noviembre solo en la casa 6.
        for mes in range(7, 11):
            guardar_liquidacion(c2, date(2026, mes, 1), self.admin)
            guardar_liquidacion(c6, date(2026, mes, 1), self.admin)
        guardar_liquidacion(c6, date(2026, 11, 1), self.admin)

        # Meses cerrados: julio a octubre en las propiedades con más movimiento.
        for propiedad in (p1, p2, p5, p6):
            self._cerrar(propiedad, range(7, 11))

        dar_de_baja(p9, self.admin)
        self.p = p

    def _resumen(self):
        self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))
        self.stdout.write(f"Responsable de los registros: {self.admin.get_full_name()} ({self.admin.cedula}).")
        self.stdout.write(f"Contraseña de las cuentas de demostración: {CLAVE_DEMO}")
        for clave, (cedula, nombre, apellido) in PROPIETARIOS.items():
            self.stdout.write(f"  Propietario {nombre} {apellido}: cédula {cedula}")
        self.stdout.write(f"  Pendiente de activar: {PENDIENTE[1]} {PENDIENTE[2]} ({PENDIENTE[0]})")
        self.stdout.write("Propiedades: " + ", ".join(p.codigo for p in self.creadas))


NOMBRES_MES = {1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio", 7: "julio", 8: "agosto",
               9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"}
