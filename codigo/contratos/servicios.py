"""Registro, versiones y terminación de contratos (RF-31 a RF-40, RF-57)."""
import calendar
import hashlib
import uuid
from datetime import date

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from inventario.models import Bien, EstadoInventario, Inventario

from .models import AdministradorExterno, Contrato, Entrega, Inquilino, Modalidad, TipoContraparte, VersionContrato

TAMANIO_MAXIMO_PDF = 10 * 1024 * 1024
CLAVE_SESION_ADJUNTOS = "contratos_adjuntos"
MENSAJE_SUPERPOSICION = "La vigencia se superpone con la de otro contrato de esta propiedad."


class EstadoContrato:
    VIGENTE = "vigente"
    PROGRAMADO = "programado"
    FINALIZADO = "finalizado"
    TERMINADO = "terminado"
    TEXTOS = {VIGENTE: "Vigente", PROGRAMADO: "Programado", FINALIZADO: "Finalizado", TERMINADO: "Terminado"}


def sumar_meses(fecha, meses):
    """Fecha de fin de una anticresis: inicio + plazo en meses (RF-33, D-13). El día se ajusta al fin de mes."""
    indice = fecha.month - 1 + meses
    anio, mes = fecha.year + indice // 12, indice % 12 + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def estado_contrato(contrato, hoy=None):
    hoy = hoy or timezone.localdate()
    if contrato.terminado_en:
        return EstadoContrato.TERMINADO
    if contrato.fecha_inicio > hoy:
        return EstadoContrato.PROGRAMADO
    if contrato.fecha_fin and contrato.fecha_fin < hoy:
        return EstadoContrato.FINALIZADO
    return EstadoContrato.VIGENTE


def contratos_superpuestos(propiedad, inicio, fin, excluir=None):
    """Contratos de la propiedad cuya vigencia toca [inicio, fin]. Sin fin significa sin vencimiento (RF-33)."""
    contratos = Contrato.objects.filter(propiedad=propiedad).filter(Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=inicio))
    if fin:
        contratos = contratos.filter(fecha_inicio__lte=fin)
    if excluir:
        contratos = contratos.exclude(pk=excluir.pk)
    return contratos


def bienes_actuales(propiedad):
    """Listado completo de bienes que se muestra en modo de consulta antes de confirmar (RF-35)."""
    return (
        Bien.objects.actuales()
        .filter(inventario__propiedad=propiedad)
        .select_related("zona")
        .order_by("zona__nombre", "nombre")
    )


# Adjuntos en espera de confirmación ---------------------------------------------------------------
# El navegador no conserva el archivo elegido al volver a mostrar la página, así que el PDF validado se
# guarda aparte hasta que el usuario confirma. La sesión guarda qué archivos son suyos.


def guardar_adjunto_pendiente(request, archivo):
    contenido = b"".join(archivo.chunks())
    token = uuid.uuid4().hex
    ruta = default_storage.save(f"contratos/pendientes/{token}.pdf", ContentFile(contenido))
    adjuntos = request.session.get(CLAVE_SESION_ADJUNTOS, {})
    # Se conservan solo los más recientes para no acumular archivos de registros abandonados.
    for viejo in list(adjuntos)[:-4]:
        default_storage.delete(adjuntos.pop(viejo)["ruta"])
    adjuntos[token] = {
        "ruta": ruta,
        "nombre": archivo.name[-255:],
        "sha256": hashlib.sha256(contenido).hexdigest(),
    }
    request.session[CLAVE_SESION_ADJUNTOS] = adjuntos
    return {"token": token, **adjuntos[token]}


def obtener_adjunto_pendiente(request, token):
    datos = request.session.get(CLAVE_SESION_ADJUNTOS, {}).get(token or "")
    if not datos or not default_storage.exists(datos["ruta"]):
        return None
    return {"token": token, **datos}


def descartar_adjunto_pendiente(request, adjunto):
    adjuntos = request.session.get(CLAVE_SESION_ADJUNTOS, {})
    adjuntos.pop(adjunto["token"], None)
    request.session[CLAVE_SESION_ADJUNTOS] = adjuntos
    default_storage.delete(adjunto["ruta"])


def _nueva_version(contrato, numero, fecha_efectiva, fecha_fin, adjunto, entrega, usuario):
    propiedad = contrato.propiedad
    # Se bloquea el inventario para que su estado no cambie entre la lectura y el guardado (RF-36).
    inventario = Inventario.objects.select_for_update().get(propiedad=propiedad)
    if entrega == Entrega.CON_ENTREGA and not bienes_actuales(propiedad).exists():
        raise ValidationError("La propiedad ya no tiene bienes en el inventario: elige «Sin entrega de bienes».")
    with default_storage.open(adjunto["ruta"], "rb") as origen:
        contenido = origen.read()
    version = VersionContrato(
        contrato=contrato,
        titularidad=propiedad.titularidad_vigente,
        numero=numero,
        fecha_efectiva=fecha_efectiva,
        fecha_fin=fecha_fin,
        documento_nombre=adjunto["nombre"],
        sha256=adjunto["sha256"],
        entrega=entrega,
        inventario_pendiente=inventario.estado == EstadoInventario.PENDIENTE_REVISION,
        registrado_por=usuario,
    )
    version.documento.save(adjunto["nombre"], ContentFile(contenido), save=False)
    version.save()
    return version


def _traducir_superposicion(error):
    if "contrato_sin_superposicion" in str(error):
        raise ValidationError(MENSAJE_SUPERPOSICION) from error
    raise error


def registrar_contrato(propiedad, datos, adjunto, usuario):
    """Contrato + PDF como versión 1 + indicación de entrega, en una sola operación (RF-34, RF-36, RF-37)."""
    try:
        with transaction.atomic():
            contrato = Contrato(
                propiedad=propiedad,
                titularidad=propiedad.titularidad_vigente,
                modalidad=datos["modalidad"],
                tipo_contraparte=datos["tipo_contraparte"],
                fecha_inicio=datos["fecha_inicio"],
                fecha_fin=datos["fecha_fin"],
                registrado_por=usuario,
            )
            if datos["modalidad"] == Modalidad.ANTICRESIS:
                contrato.monto_anticresis = datos["monto_anticresis"]
                contrato.plazo_meses = datos["plazo_meses"]
            if datos["tipo_contraparte"] == TipoContraparte.INQUILINO:
                contrato.inquilino = Inquilino.obtener_o_crear(datos["contraparte"])[0]
            else:
                contrato.administrador_externo = AdministradorExterno.obtener_o_crear(datos["contraparte"])[0]
            contrato.save()
            _nueva_version(
                contrato, 1, contrato.fecha_inicio, contrato.fecha_fin, adjunto, datos["entrega"], usuario
            )
    except IntegrityError as error:
        _traducir_superposicion(error)
    return contrato


def registrar_version(contrato, datos, adjunto, usuario):
    """Renovación o modificación: nueva versión con su PDF, fecha efectiva y entrega (RF-40)."""
    try:
        with transaction.atomic():
            contrato = Contrato.objects.select_for_update().select_related("propiedad").get(pk=contrato.pk)
            numero = (contrato.versiones.aggregate(n=Max("numero"))["n"] or 0) + 1
            version = _nueva_version(
                contrato, numero, datos["fecha_efectiva"], datos["fecha_fin"], adjunto, datos["entrega"], usuario
            )
    except IntegrityError as error:
        _traducir_superposicion(error)
    return version


def terminar_contrato(contrato, usuario):
    """La fecha de fin pasa a ser el día de la confirmación y queda registrado quién lo terminó (RF-57, D-3)."""
    with transaction.atomic():
        contrato = Contrato.objects.select_for_update().get(pk=contrato.pk)
        if estado_contrato(contrato) != EstadoContrato.VIGENTE:
            raise ValidationError("Solo se puede terminar un contrato vigente.")
        contrato.fecha_fin = timezone.localdate()
        contrato.terminado_en = timezone.now()
        contrato.terminado_por = usuario
        contrato.save(update_fields=["fecha_fin", "terminado_en", "terminado_por"])
    return contrato
