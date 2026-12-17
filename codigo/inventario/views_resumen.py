"""Vista general de inventarios e incidencias (menú lateral) de las propiedades activas del usuario.
El registro de bienes e incidencias sigue en la página de cada propiedad."""
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import render

from propiedades.consultas import con_datos_de_listado, filtrar, propiedades_visibles
from usuarios.models import Rol

from .models import Bien, EstadoIncidencia, EstadoInventario, Incidencia

POR_PAGINA = 25


@login_required
def resumen(request):
    if request.user.rol not in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        raise PermissionDenied
    estado = request.GET.get("estado") if request.GET.get("estado") in EstadoInventario.values else ""
    buscar = request.GET.get("buscar", "").strip()[:100]
    bienes = Bien.objects.actuales().filter(inventario__propiedad=OuterRef("pk")).order_by().values("inventario__propiedad")
    incidencias = (
        Incidencia.objects.filter(propiedad=OuterRef("pk"), estado=EstadoIncidencia.ACTIVA)
        .order_by().values("propiedad").annotate(n=Count("pk")).values("n")
    )
    valor = ExpressionWrapper(F("cantidad") * F("valor_unitario"), output_field=DecimalField(max_digits=18, decimal_places=2))
    propiedades = filtrar(con_datos_de_listado(propiedades_visibles(request.user)), buscar=buscar).select_related("inventario")
    if estado:
        propiedades = propiedades.filter(inventario__estado=estado)
    propiedades = propiedades.annotate(
        num_bienes=Coalesce(Subquery(bienes.annotate(n=Sum("cantidad")).values("n")[:1]), 0),
        valor_bienes=Coalesce(
            Subquery(bienes.annotate(v=Sum(valor)).values("v")[:1]), Value(Decimal("0")),
            output_field=DecimalField(max_digits=18, decimal_places=2),
        ),
        incidencias_activas=Coalesce(Subquery(incidencias[:1]), 0),
    ).order_by("codigo")
    parametros = {k: v for k, v in (("estado", estado), ("buscar", buscar)) if v}
    return render(request, "inventario/resumen.html", {
        "pagina": Paginator(propiedades, POR_PAGINA).get_page(request.GET.get("pagina")),
        "estados": EstadoInventario.choices,
        "estado": estado,
        "buscar": buscar,
        "es_admin": request.user.rol == Rol.ADMINISTRADOR,
        "parametros": parametros,
    })
