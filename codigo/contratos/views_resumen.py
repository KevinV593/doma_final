"""Vista general de contratos (menú lateral): los contratos de todas las propiedades que el usuario puede
consultar. La gestión sigue en la página de contratos de cada propiedad."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone

from propiedades.consultas import propiedades_consultables
from usuarios.models import Rol

from .models import Contrato, Modalidad
from .servicios import EstadoContrato, estado_contrato

POR_PAGINA = 25
FILTROS = (
    ("vigentes", "Vigentes"),
    ("programados", "Programados"),
    ("cerrados", "Finalizados y terminados"),
    ("todos", "Todos"),
)
ESTADOS_DEL_FILTRO = {
    "vigentes": {EstadoContrato.VIGENTE},
    "programados": {EstadoContrato.PROGRAMADO},
    "cerrados": {EstadoContrato.FINALIZADO, EstadoContrato.TERMINADO},
}


def _sin_tildes(texto):
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


@login_required
def resumen(request):
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        raise PermissionDenied
    filtro = request.GET.get("estado") if request.GET.get("estado") in dict(FILTROS) else "vigentes"
    modalidad = request.GET.get("modalidad") if request.GET.get("modalidad") in Modalidad.values else ""
    buscar = request.GET.get("buscar", "").strip()[:100]
    hoy = timezone.localdate()
    contratos = (
        Contrato.objects.filter(propiedad__in=propiedades_consultables(request.user))
        .select_related("propiedad", "inquilino", "administrador_externo", "titularidad__propietario")
        .order_by("propiedad__codigo", "-fecha_inicio")
    )
    if modalidad:
        contratos = contratos.filter(modalidad=modalidad)
    lista = []
    palabras = _sin_tildes(buscar).split()
    for c in contratos:
        c.estado = estado_contrato(c, hoy)
        c.estado_texto = EstadoContrato.TEXTOS[c.estado]
        if filtro in ESTADOS_DEL_FILTRO and c.estado not in ESTADOS_DEL_FILTRO[filtro]:
            continue
        texto = _sin_tildes(f"{c.propiedad.codigo} {c.propiedad.direccion} {c.contraparte}")
        if all(p in texto for p in palabras):
            lista.append(c)
    parametros = {k: v for k, v in (("estado", filtro), ("modalidad", modalidad), ("buscar", buscar)) if v}
    return render(request, "contratos/resumen.html", {
        "pagina": Paginator(lista, POR_PAGINA).get_page(request.GET.get("pagina")),
        "filtros": FILTROS,
        "filtro": filtro,
        "modalidad": modalidad,
        "modalidades": Modalidad.choices,
        "buscar": buscar,
        "es_admin": request.user.rol == Rol.ADMINISTRADOR,
        "parametros": parametros,
    })
