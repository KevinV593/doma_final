"""Módulo «Propietarios»: el Administrador da de alta, activa o desactiva y edita las cuentas de los
propietarios sin entrar al admin de Django. No hay eliminación: la titularidad conserva el historial."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from urllib.parse import urlencode

from django.contrib.postgres.lookups import Unaccent
from django.db.models import CharField, Count, F, Q, Value
from django.db.models.functions import Concat
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import EditarPropietarioForm, NuevaClaveForm, NuevoPropietarioForm
from .models import Rol, Usuario

POR_PAGINA = 20
ESTADOS = (("pendiente", "Pendientes de activar"), ("activo", "Activos"), ("inactivo", "Inactivos"))


def _exigir_admin(usuario):
    if usuario.rol != Rol.ADMINISTRADOR:
        raise PermissionDenied


def _propietario(pk):
    return get_object_or_404(Usuario, pk=pk, rol=Rol.PROPIETARIO)


def _filtrar(qs, estado, buscar):
    if estado == "pendiente":
        qs = qs.filter(is_active=False, last_login__isnull=True)
    elif estado == "activo":
        qs = qs.filter(is_active=True)
    elif estado == "inactivo":
        qs = qs.filter(is_active=False, last_login__isnull=False)
    if buscar:
        # Sin distinguir mayúsculas ni tildes, como el buscador de propiedades.
        qs = qs.annotate(
            _texto=Unaccent(Concat(F("cedula"), Value(" "), F("first_name"), Value(" "), F("last_name"),
                                   Value(" "), F("email"), output_field=CharField()))
        )
        for palabra in buscar.split():
            qs = qs.filter(_texto__icontains=Unaccent(Value(palabra)))
    return qs


def _pagina(request, **extra):
    estado = request.GET.get("estado", "") if request.GET.get("estado") in dict(ESTADOS) else ""
    buscar = request.GET.get("buscar", "").strip()[:100]
    base = Usuario.objects.filter(rol=Rol.PROPIETARIO).annotate(
        num_propiedades=Count("titularidades__propiedad", filter=Q(titularidades__fin__isnull=True), distinct=True)
    )
    pendientes = base.filter(is_active=False, last_login__isnull=True).count()
    lista = _filtrar(base, estado, buscar).order_by("is_active", "last_name", "first_name")
    pagina = Paginator(lista, POR_PAGINA).get_page(request.GET.get("pagina"))
    parametros = {k: v for k, v in request.GET.items() if k in ("estado", "buscar") and v}
    contexto = {
        "pagina": pagina,
        "estado": estado,
        "buscar": buscar,
        "estados": ESTADOS,
        "pendientes": pendientes,
        "query": urlencode(parametros),
        "query_sin_estado": urlencode({k: v for k, v in parametros.items() if k != "estado"}),
        "form_nuevo": NuevoPropietarioForm(),
    }
    contexto.update(extra)
    # Ventanas abiertas por enlace: ?nuevo=1, ?editar=<id>, ?clave=<id>, ?activar=<id>, ?desactivar=<id>.
    if "ventana" not in extra:
        if request.GET.get("nuevo") == "1":
            contexto["ventana"] = "nuevo"
        for accion in ("editar", "clave", "activar", "desactivar"):
            valor = request.GET.get(accion, "")
            if valor.isdigit():
                elegido = get_object_or_404(base, pk=valor)
                contexto.update(ventana=accion, elegido=elegido)
                if accion == "editar":
                    contexto["form_editar"] = EditarPropietarioForm(instance=elegido)
                if accion == "clave":
                    contexto["form_clave"] = NuevaClaveForm(elegido)
    return render(request, "usuarios/propietarios.html", contexto)


def _volver(request):
    return redirect(reverse("propietarios:listado") + ("?" + request.POST["query"] if request.POST.get("query") else ""))


@login_required
def listado(request):
    _exigir_admin(request.user)
    return _pagina(request)


@login_required
@require_POST
def nuevo(request):
    _exigir_admin(request.user)
    form = NuevoPropietarioForm(request.POST)
    if not form.is_valid():
        return _pagina(request, form_nuevo=form, ventana="nuevo")
    usuario = form.save()
    messages.success(request, f"Se registró a {usuario.get_full_name()}. Ya puede ingresar con su cédula.")
    return _volver(request)


@login_required
@require_POST
def editar(request, pk):
    _exigir_admin(request.user)
    elegido = _propietario(pk)
    form = EditarPropietarioForm(request.POST, instance=elegido)
    if not form.is_valid():
        return _pagina(request, form_editar=form, elegido=elegido, ventana="editar")
    form.save()
    messages.success(request, f"Se actualizaron los datos de {elegido.get_full_name()}.")
    return _volver(request)


@login_required
@require_POST
def clave(request, pk):
    _exigir_admin(request.user)
    elegido = _propietario(pk)
    form = NuevaClaveForm(elegido, request.POST)
    if not form.is_valid():
        return _pagina(request, form_clave=form, elegido=elegido, ventana="clave")
    form.save()
    messages.success(request, f"Se asignó una nueva contraseña a {elegido.get_full_name()}. Compártela con él o ella de forma segura.")
    return _volver(request)


def _cambiar_estado(request, pk, activo):
    _exigir_admin(request.user)
    elegido = _propietario(pk)
    if elegido.is_active != activo:
        elegido.is_active = activo
        elegido.save(update_fields=["is_active"])
    if activo:
        messages.success(request, f"La cuenta de {elegido.get_full_name()} está activa. Ya puede ingresar.")
    else:
        messages.success(request, f"La cuenta de {elegido.get_full_name()} quedó inactiva. Sus propiedades se conservan.")
    return _volver(request)


@login_required
@require_POST
def activar(request, pk):
    return _cambiar_estado(request, pk, True)


@login_required
@require_POST
def desactivar(request, pk):
    return _cambiar_estado(request, pk, False)
