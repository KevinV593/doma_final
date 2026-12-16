"""Fotografías de bienes: validación y reducción con Pillow.

Se acepta JPG, PNG o WebP de hasta 5 MB. La imagen se gira según la orientación de la cámara, se reduce
a 1600 px en el lado mayor y se guarda como JPEG sin metadatos (por ejemplo, sin la ubicación GPS).
"""
import io
from pathlib import Path

from django import forms
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

TAMANIO_MAXIMO_FOTO = 5 * 1024 * 1024
LADO_MAXIMO = 1600
EXTENSIONES = (".jpg", ".jpeg", ".png", ".webp")
FORMATOS = {"JPEG", "PNG", "WEBP"}


def procesar_fotografia(archivo):
    """Valida la foto y devuelve un JPEG reducido listo para guardar."""
    if not archivo.name.lower().endswith(EXTENSIONES):
        raise forms.ValidationError("La fotografía debe ser JPG, PNG o WebP.")
    if archivo.size > TAMANIO_MAXIMO_FOTO:
        raise forms.ValidationError("La fotografía supera el tamaño máximo permitido de 5 MB.")
    try:
        archivo.seek(0)
        imagen = Image.open(archivo)
        if imagen.format not in FORMATOS:
            raise forms.ValidationError("La fotografía debe ser JPG, PNG o WebP.")
        imagen.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise forms.ValidationError("El archivo no es una imagen válida.")
    imagen = ImageOps.exif_transpose(imagen)
    if imagen.mode in ("RGBA", "LA", "P"):
        fondo = Image.new("RGB", imagen.size, "white")
        fondo.paste(imagen.convert("RGBA"), mask=imagen.convert("RGBA").getchannel("A"))
        imagen = fondo
    imagen = imagen.convert("RGB")
    imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=85, optimize=True)
    return ContentFile(salida.getvalue(), name=f"{Path(archivo.name).stem[:80] or 'fotografia'}.jpg")
