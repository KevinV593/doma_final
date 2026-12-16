"""PDF adjuntos: validación (RF-34, RF-40, RF-43) y archivos en espera mientras se corrige o revisa un formulario.

El navegador no conserva el archivo elegido al volver a mostrar la página, así que el PDF validado se guarda
aparte hasta que el formulario se guarda. La sesión guarda qué archivos son del usuario.
"""
import hashlib
import uuid

from django import forms
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

TAMANIO_MAXIMO_PDF = 10 * 1024 * 1024
CLAVE_SESION = "adjuntos_pendientes"


def validar_pdf(archivo):
    """Extensión .pdf, tamaño máximo de 10 MB y cabecera %PDF."""
    if not archivo.name.lower().endswith(".pdf"):
        raise forms.ValidationError("El archivo debe estar en formato PDF (.pdf).")
    if archivo.size > TAMANIO_MAXIMO_PDF:
        raise forms.ValidationError("El PDF supera el tamaño máximo permitido de 10 MB.")
    archivo.seek(0)
    if not archivo.read(5).startswith(b"%PDF-"):
        raise forms.ValidationError("El archivo no es un PDF válido.")
    archivo.seek(0)
    return archivo


def guardar_adjunto_pendiente(request, archivo, extension=".pdf"):
    contenido = b"".join(archivo.chunks())
    token = uuid.uuid4().hex
    ruta = default_storage.save(f"pendientes/{token}{extension}", ContentFile(contenido))
    adjuntos = request.session.get(CLAVE_SESION, {})
    # Se conservan solo los más recientes para no acumular archivos de formularios abandonados.
    for viejo in list(adjuntos)[:-4]:
        default_storage.delete(adjuntos.pop(viejo)["ruta"])
    adjuntos[token] = {"ruta": ruta, "nombre": archivo.name[-255:], "sha256": hashlib.sha256(contenido).hexdigest()}
    request.session[CLAVE_SESION] = adjuntos
    return {"token": token, **adjuntos[token]}


def obtener_adjunto_pendiente(request, token):
    datos = request.session.get(CLAVE_SESION, {}).get(token or "")
    if not datos or not default_storage.exists(datos["ruta"]):
        return None
    return {"token": token, **datos}


def descartar_adjunto_pendiente(request, adjunto):
    adjuntos = request.session.get(CLAVE_SESION, {})
    adjuntos.pop(adjunto["token"], None)
    request.session[CLAVE_SESION] = adjuntos
    default_storage.delete(adjunto["ruta"])


def adjunto_del_formulario(request, form, campo, extension=".pdf"):
    """Guarda el PDF recién validado del formulario, o conserva el que ya estaba en espera (form.adjunto)."""
    archivo = getattr(form, "cleaned_data", {}).get(campo)
    if archivo:
        anterior = form.adjunto
        form.adjunto = guardar_adjunto_pendiente(request, archivo, extension)
        if anterior:
            descartar_adjunto_pendiente(request, anterior)
    return form.adjunto


def leer_adjunto(adjunto):
    with default_storage.open(adjunto["ruta"], "rb") as origen:
        return ContentFile(origen.read())
