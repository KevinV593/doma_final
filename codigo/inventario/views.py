"""Inventario actual de una propiedad (RF-19 a RF-29)."""
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from comun.archivos import adjunto_del_formulario, descartar_adjunto_pendiente, leer_adjunto, obtener_adjunto_pendiente
from propiedades.consultas import propiedades_consultables
from propiedades.models import EstadoPropiedad
from usuarios.models import Rol

from .forms import BienForm, ZonaForm
from .models import Bien, EstadoInventario
from .servicios import (
    SUGERENCIAS_ZONAS,
    confirmar_sin_bienes,
    eliminar_registro_actual,
    guardar_bien,
    retirar_bien,
    sugerencias_de_bienes,
)


def _propiedad(request, codigo):
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        raise PermissionDenied("Tu rol no tiene acceso al inventario.")
    return get_object_or_404(propiedades_consultables(request.user).select_related("inventario"), codigo=codigo)


def _exigir_gestion(propiedad):
    """Solo se gestiona el inventario de propiedades activas (RF-19)."""
    if propiedad.estado != EstadoPropiedad.ACTIVA:
        raise PermissionDenied("La propiedad está dada de baja: su inventario solo puede consultarse.")


def _pagina(request, propiedad, **extra):
    inventario = propiedad.inventario
    actuales = Bien.objects.actuales().filter(inventario=inventario).order_by("nombre")
    zonas = list(inventario.zonas.order_by("nombre").prefetch_related(Prefetch("bienes", queryset=actuales, to_attr="actuales")))
    sin_zona = list(actuales.filter(zona__isnull=True))
    total = sum((b.valor_total for b in actuales), Decimal("0"))
    filtro = request.GET.get("zona", "")
    contexto = {
        "propiedad": propiedad,
        "inventario": inventario,
        "zonas": zonas,
        "sin_zona": sin_zona,
        "cantidad_bienes": actuales.count(),
        "total": total,
        "filtro": filtro,
        "gestionable": propiedad.estado == EstadoPropiedad.ACTIVA,
        "sugerencias": SUGERENCIAS_ZONAS.get(propiedad.tipo, []),
        "sugerencias_bienes": sugerencias_de_bienes(inventario),
        "form_zona": ZonaForm(inventario=inventario),
        "form_bien": BienForm(inventario=inventario),
        "zona_editada": None,
        "bien_editado": None,
    }
    contexto.update(extra)
    return render(request, "inventario/inventario.html", contexto)


def _volver(propiedad):
    return redirect("inventario:ver", codigo=propiedad.codigo)


@login_required
def ver(request, codigo):
    """Consulta del inventario con zonas, bienes y totales (RF-20, RF-24). ?editar_bien / ?renombrar abren la ventana."""
    propiedad = _propiedad(request, codigo)
    extra = {}
    inventario = propiedad.inventario
    if propiedad.estado == EstadoPropiedad.ACTIVA:
        if request.GET.get("editar_bien", "").isdigit():
            bien = get_object_or_404(Bien.objects.actuales(), pk=request.GET["editar_bien"], inventario=inventario)
            extra = {"form_bien": BienForm(instance=bien, inventario=inventario), "bien_editado": bien, "ventana": "bien"}
        elif request.GET.get("renombrar", "").isdigit():
            zona = get_object_or_404(inventario.zonas, pk=request.GET["renombrar"])
            extra = {"form_zona": ZonaForm(instance=zona, inventario=inventario), "zona_editada": zona, "ventana": "zona"}
        elif request.GET.get("nuevo") in ("bien", "zona"):
            extra = {"ventana": request.GET["nuevo"]}
    return _pagina(request, propiedad, **extra)


@login_required
@require_POST
def guardar_zona(request, codigo, zona_id=None):
    """Crear (RF-22) o renombrar (RF-26) una zona."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    inventario = propiedad.inventario
    zona = get_object_or_404(inventario.zonas, pk=zona_id) if zona_id else None
    form = ZonaForm(request.POST, instance=zona, inventario=inventario)
    if not form.is_valid():
        return _pagina(request, propiedad, form_zona=form, zona_editada=zona, ventana="zona")
    form.save()
    messages.success(request, f"Zona «{form.instance.nombre}» {'renombrada' if zona else 'creada'}.")
    return _volver(propiedad)


@login_required
@require_POST
def eliminar_zona(request, codigo, zona_id):
    """Elimina la zona; sus bienes quedan sin zona y conservan su valor (RF-27)."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    zona = get_object_or_404(propiedad.inventario.zonas, pk=zona_id)
    nombre = zona.nombre
    zona.delete()
    messages.success(request, f"Zona «{nombre}» eliminada. Sus bienes quedaron sin zona.")
    return _volver(propiedad)


@login_required
@require_POST
def guardar_bien_vista(request, codigo, bien_id=None):
    """Agregar (RF-23) o editar (RF-25) un bien, con zona nueva y fotografía opcionales."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    inventario = propiedad.inventario
    bien = get_object_or_404(Bien.objects.actuales(), pk=bien_id, inventario=inventario) if bien_id else None
    adjunto = obtener_adjunto_pendiente(request, request.POST.get("fotografia_token"))
    form = BienForm(request.POST, request.FILES, instance=bien, inventario=inventario, adjunto=adjunto)
    valido = form.is_valid()
    # La foto ya validada se conserva aparte si hay que corregir otro campo.
    adjunto = adjunto_del_formulario(request, form, "fotografia_archivo", extension=".jpg")
    if not valido:
        return _pagina(request, propiedad, form_bien=form, bien_editado=bien, ventana="bien", adjunto_foto=adjunto)
    zona_nueva = form.cleaned_data["zona_nueva"]
    guardar_bien(
        form.save(commit=False), request.user, zona_nueva=zona_nueva,
        fotografia=leer_adjunto(adjunto) if adjunto else None,
        nombre_fotografia=adjunto["nombre"] if adjunto else "",
        quitar_fotografia=form.cleaned_data["quitar_fotografia"],
    )
    if adjunto:
        descartar_adjunto_pendiente(request, adjunto)
    texto = f"Bien «{form.instance.nombre}» {'actualizado' if bien else 'agregado'}."
    if zona_nueva:
        texto += f" Quedó en la zona «{form.instance.zona.nombre}»."
    messages.success(request, texto)
    return _volver(propiedad)


@login_required
def fotografia(request, codigo, bien_id):
    """Fotografía del bien, solo para quien puede consultar la propiedad. Incluye bienes retirados (historial)."""
    propiedad = _propiedad(request, codigo)
    bien = get_object_or_404(Bien, pk=bien_id, inventario__propiedad=propiedad)
    if not bien.fotografia:
        raise Http404("El bien no tiene fotografía.")
    return FileResponse(bien.fotografia.open("rb"), content_type="image/jpeg")


@login_required
@require_POST
def retirar(request, codigo, bien_id):
    """Retira un bien previa confirmación y actualiza el total (RF-28)."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    bien = get_object_or_404(Bien.objects.actuales(), pk=bien_id, inventario=propiedad.inventario)
    nombre = bien.nombre
    retirar_bien(bien, request.user, sin_bienes=request.POST.get("sin_bienes") == "on")
    messages.success(request, f"Bien «{nombre}» retirado del inventario.")
    return _volver(propiedad)


@login_required
@require_POST
def sin_bienes(request, codigo):
    """«Confirmar que está sin bienes» (RF-21)."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    try:
        confirmar_sin_bienes(propiedad.inventario)
    except ValueError:
        messages.error(request, "El inventario tiene bienes: retíralos antes de confirmar que está sin bienes.")
    else:
        messages.success(request, "Se confirmó que la propiedad está sin bienes.")
    return _volver(propiedad)


@login_required
@require_POST
def eliminar_registro(request, codigo):
    """Elimina el registro actual de bienes: zonas y bienes; vuelve a «Pendiente de revisión» (RF-29)."""
    propiedad = _propiedad(request, codigo)
    _exigir_gestion(propiedad)
    eliminar_registro_actual(propiedad.inventario, request.user)
    messages.success(request, "Se eliminó el registro actual de bienes. El inventario quedó «Pendiente de revisión».")
    return _volver(propiedad)
