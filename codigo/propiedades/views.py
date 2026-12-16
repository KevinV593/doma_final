from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from usuarios.models import Rol, Usuario

from .consultas import (
    ESTADOS_OCUPACION,
    con_datos_de_listado,
    contrato_vigente,
    filtrar,
    historial_registrado,
    propiedades_consultables,
    propiedades_de_baja,
    propiedades_visibles,
)
from .forms import CambioTitularForm, EditarPropiedadForm, PropiedadForm
from .models import EstadoPropiedad, TipoPropiedad
from .servicios import cambiar_titularidad, dar_de_baja, eliminar_propiedad, registrar_propiedad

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
    ver_bajas = request.GET.get("bajas") == "1"

    base = propiedades_de_baja(usuario) if ver_bajas else propiedades_visibles(usuario)
    propiedades = filtrar(con_datos_de_listado(base), **filtros)
    pagina = Paginator(propiedades.order_by("codigo"), POR_PAGINA).get_page(request.GET.get("pagina"))

    # Parámetros actuales sin la vista ni la página, para los enlaces del selector y la paginación.
    parametros = {k: v for k, v in request.GET.items() if k not in ("vista", "pagina") and v}

    contexto = {
        "es_admin": es_admin,
        "titulo": ("Propiedades dadas de baja" if ver_bajas else "Propiedades" if es_admin else "Mis propiedades"),
        "ver_bajas": ver_bajas,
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


def _propiedad_de_la_ficha(request, codigo):
    _exigir_rol_con_propiedades(request.user)
    return get_object_or_404(con_datos_de_listado(propiedades_consultables(request.user)), codigo=codigo)


def _exigir_activa(propiedad):
    if propiedad.estado != EstadoPropiedad.ACTIVA:
        raise PermissionDenied("La propiedad está dada de baja y solo puede consultarse.")


def _contexto_ficha(request, propiedad, **extra):
    activa = propiedad.estado == EstadoPropiedad.ACTIVA
    motivos = historial_registrado(propiedad) if activa else []
    contexto = {
        "propiedad": propiedad,
        "titular": propiedad.titularidad_vigente,
        "titularidades": propiedad.titularidades.select_related("propietario", "registrado_por").order_by("-inicio"),
        "activa": activa,
        "se_puede_eliminar": activa and not motivos,
        "motivos_historial": motivos,
        "contrato_vigente": contrato_vigente(propiedad) if activa and motivos else None,
        "pestana": request.GET.get("pestana") if request.GET.get("pestana") in ("general", "titularidad") else "general",
        "form_editar": EditarPropiedadForm(instance=propiedad, usuario=request.user) if activa else None,
        "puede_cambiar_titular": activa and request.user.rol == Rol.ADMINISTRADOR and propiedad.titularidad_vigente,
        "hoy": timezone.localdate(),
    }
    if contexto["puede_cambiar_titular"]:
        contexto["form_titular"] = CambioTitularForm(saliente=contexto["titular"].propietario)
    contexto.update(extra)
    return contexto


@login_required
def ficha(request, codigo):
    """Ficha de una propiedad con su titularidad vigente y anteriores. RF-10, RF-13."""
    propiedad = _propiedad_de_la_ficha(request, codigo)
    recien_registrada = request.session.pop("propiedad_registrada", None) == propiedad.codigo
    return render(request, "propiedades/ficha.html", _contexto_ficha(request, propiedad, recien_registrada=recien_registrada))


@login_required
def editar(request, codigo):
    """Edición de una propiedad activa con las mismas validaciones del alta. RF-11."""
    propiedad = _propiedad_de_la_ficha(request, codigo)
    _exigir_activa(propiedad)
    if request.method != "POST":
        return render(request, "propiedades/ficha.html", _contexto_ficha(request, propiedad, ventana="editar"))
    form = EditarPropiedadForm(request.POST, instance=propiedad, usuario=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Los cambios de la propiedad se guardaron.")
        return redirect("propiedades:ficha", codigo=propiedad.codigo)
    propiedad.refresh_from_db()
    return render(
        request, "propiedades/ficha.html", _contexto_ficha(request, propiedad, form_editar=form, ventana="editar")
    )


@login_required
@require_POST
def eliminar(request, codigo):
    """Eliminación de una propiedad registrada por error, solo con sus datos de alta. RF-12."""
    propiedad = _propiedad_de_la_ficha(request, codigo)
    _exigir_activa(propiedad)
    if historial_registrado(propiedad):
        messages.error(request, "La propiedad ya tiene historial registrado: no se puede eliminar, solo dar de baja.")
        return redirect("propiedades:ficha", codigo=propiedad.codigo)
    texto = f"Se eliminó la propiedad {propiedad.codigo} · {propiedad.direccion}."
    eliminar_propiedad(propiedad)
    messages.success(request, texto)
    return redirect("propiedades:listado")


@login_required
@require_POST
def baja(request, codigo):
    """Baja de una propiedad con historial; se impide si tiene un contrato vigente. RF-13."""
    propiedad = _propiedad_de_la_ficha(request, codigo)
    _exigir_activa(propiedad)
    if not historial_registrado(propiedad):
        messages.error(request, "Esta propiedad no tiene historial: elimínala en lugar de darla de baja.")
        return redirect("propiedades:ficha", codigo=propiedad.codigo)
    if contrato_vigente(propiedad):
        messages.error(request, "No se puede dar de baja: la propiedad tiene un contrato vigente.")
        return redirect("propiedades:ficha", codigo=propiedad.codigo)
    dar_de_baja(propiedad, request.user)
    messages.success(request, f"La propiedad {propiedad.codigo} se dio de baja. Su historial sigue disponible para consulta.")
    return redirect("propiedades:listado")


@login_required
def cambiar_titular(request, codigo):
    """Cambio de titularidad inmediato, solo Administrador (RF-14, RF-15, RF-16, RF-30)."""
    if request.user.rol != Rol.ADMINISTRADOR:
        raise PermissionDenied("Solo el Administrador puede cambiar la titularidad.")
    propiedad = _propiedad_de_la_ficha(request, codigo)
    _exigir_activa(propiedad)
    saliente = propiedad.titularidad_vigente
    if request.method != "POST":
        return render(request, "propiedades/ficha.html", _contexto_ficha(request, propiedad, ventana="titular"))
    form = CambioTitularForm(request.POST, saliente=saliente.propietario)
    if not form.is_valid():
        return render(
            request, "propiedades/ficha.html", _contexto_ficha(request, propiedad, form_titular=form, ventana="titular")
        )
    entrante = form.cleaned_data["titular"]
    if request.POST.get("paso") == "revisar":
        return render(
            request,
            "propiedades/ficha.html",
            _contexto_ficha(request, propiedad, form_titular=form, ventana="confirmar_titular", entrante=entrante),
        )
    cambiar_titularidad(propiedad, entrante, request.user)
    messages.success(
        request,
        f"{entrante.get_full_name()} es desde hoy el titular de {propiedad.codigo}. "
        f"{saliente.propietario.get_full_name()} ya no la verá en «Mis propiedades».",
    )
    return redirect(f"{reverse('propiedades:ficha', args=[propiedad.codigo])}?pestana=titularidad")
