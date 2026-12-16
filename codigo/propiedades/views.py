from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from usuarios.models import Rol, Usuario

from .consultas import ESTADOS_OCUPACION, con_datos_de_listado, filtrar, propiedades_visibles
from .forms import PropiedadForm
from .models import TipoPropiedad
from .servicios import registrar_propiedad

VISTAS = ("tabla", "tarjetas")
POR_PAGINA = 12


def _exigir_rol_con_propiedades(usuario):
    if usuario.rol not in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        raise PermissionDenied("Tu rol no tiene acceso al listado de propiedades.")


@login_required
def listado(request):
    """Propiedades (Administrador) y Mis propiedades (Propietario). RF-09."""
    _exigir_rol_con_propiedades(request.user)
    return render(request, "propiedades/listado.html", _contexto_listado(request))


def _contexto_listado(request, form=None):
    """Datos del listado. Incluye el formulario de alta, que se abre en una ventana sobre el listado."""
    usuario = request.user
    es_admin = usuario.rol == Rol.ADMINISTRADOR

    filtros = {
        "buscar": request.GET.get("buscar", "").strip()[:100],
        "tipo": request.GET.get("tipo", "") if request.GET.get("tipo") in TipoPropiedad.values else "",
        "ocupacion": request.GET.get("estado", "") if request.GET.get("estado") in dict(ESTADOS_OCUPACION) else "",
        "propietario": request.GET.get("propietario", "") if es_admin else "",
    }
    vista = request.GET.get("vista") if request.GET.get("vista") in VISTAS else "tabla"

    propiedades = filtrar(con_datos_de_listado(propiedades_visibles(usuario)), **filtros)
    pagina = Paginator(propiedades.order_by("codigo"), POR_PAGINA).get_page(request.GET.get("pagina"))

    # Parámetros actuales sin la vista ni la página, para los enlaces del selector y la paginación.
    parametros = {k: v for k, v in request.GET.items() if k not in ("vista", "pagina") and v}

    contexto = {
        "es_admin": es_admin,
        "titulo": "Propiedades" if es_admin else "Mis propiedades",
        "subtitulo": "Administra el portafolio inmobiliario" if es_admin else "Consulta los inmuebles de tu titularidad",
        "pagina": pagina,
        "vista": vista,
        "filtros": filtros,
        "hay_filtros": any(filtros.values()),
        "tipos": TipoPropiedad.choices,
        "estados": ESTADOS_OCUPACION,
        "propietarios": (
            Usuario.objects.filter(rol=Rol.PROPIETARIO, titularidades__fin__isnull=True)
            .distinct()
            .order_by("first_name", "last_name")
            if es_admin
            else []
        ),
        "query_sin_vista": urlencode(parametros),
        "query_con_vista": urlencode({**parametros, "vista": vista}),
        "query_sin_estado": urlencode({**{k: v for k, v in parametros.items() if k != "estado"}, "vista": vista}),
        "form": form or PropiedadForm(usuario=usuario),
    }
    return contexto


@login_required
def nueva(request):
    """Alta de propiedad (RF-01 a RF-07). Al guardar se muestra la confirmación en la ficha (RF-08)."""
    _exigir_rol_con_propiedades(request.user)
    form = PropiedadForm(request.POST or None, usuario=request.user)
    contexto = {"ventana": "nueva"}
    if request.method == "POST" and form.is_valid():
        if request.POST.get("paso") == "revisar":
            # Resumen antes de guardar (maqueta «Confirmar nueva propiedad»).
            contexto = {
                "ventana": "confirmar",
                "resumen": form.cleaned_data,
                "tipo_texto": TipoPropiedad(form.cleaned_data["tipo"]).label,
                "titular_nuevo": form.titular,
            }
        else:
            propiedad = registrar_propiedad(form.save(commit=False), form.titular, request.user)
            request.session["propiedad_registrada"] = propiedad.codigo
            return redirect("propiedades:ficha", codigo=propiedad.codigo)
    return render(request, "propiedades/listado.html", {**_contexto_listado(request, form), **contexto})


@login_required
def ficha(request, codigo):
    """Ficha de solo lectura de una propiedad visible para el usuario. RF-10."""
    _exigir_rol_con_propiedades(request.user)
    propiedad = get_object_or_404(con_datos_de_listado(propiedades_visibles(request.user)), codigo=codigo)
    recien_registrada = request.session.pop("propiedad_registrada", None) == propiedad.codigo
    return render(
        request,
        "propiedades/ficha.html",
        {"propiedad": propiedad, "titular": propiedad.titularidad_vigente, "recien_registrada": recien_registrada},
    )
