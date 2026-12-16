"""Consultas del listado de propiedades según el rol (RF-09)."""
from django.contrib.postgres.lookups import Unaccent
from django.db.models import CharField, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Concat
from django.utils import timezone

from contratos.models import Contrato, Modalidad
from usuarios.models import Rol

from .models import EstadoPropiedad, Propiedad, Titularidad

# Estado de ocupación que se muestra en el listado: la modalidad del contrato vigente hoy o «Libre».
LIBRE = "libre"
ESTADOS_OCUPACION = [*Modalidad.choices, (LIBRE, "Libre")]


def propiedades_visibles(usuario):
    """Administrador: todas las activas. Propietario: las activas de las que es titular vigente."""
    activas = Propiedad.objects.filter(estado=EstadoPropiedad.ACTIVA)
    if usuario.rol == Rol.ADMINISTRADOR:
        return activas
    if usuario.rol == Rol.PROPIETARIO:
        return activas.filter(titularidades__fin__isnull=True, titularidades__propietario=usuario)
    return Propiedad.objects.none()


def con_datos_de_listado(propiedades, hoy=None):
    """Agrega el titular vigente y la modalidad del contrato vigente en la fecha indicada."""
    hoy = hoy or timezone.localdate()
    titular = Titularidad.objects.filter(propiedad=OuterRef("pk"), fin__isnull=True)
    contrato = Contrato.objects.filter(
        Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=hoy),
        propiedad=OuterRef("pk"),
        fecha_inicio__lte=hoy,
    )
    return propiedades.annotate(
        titular_id=Subquery(titular.values("propietario_id")[:1]),
        titular_nombre=Subquery(
            titular.annotate(
                nombre=Concat(
                    F("propietario__first_name"), Value(" "), F("propietario__last_name"), output_field=CharField()
                )
            ).values("nombre")[:1]
        ),
        ocupacion=Coalesce(Subquery(contrato.values("modalidad")[:1]), Value(LIBRE), output_field=CharField()),
    )


def filtrar(propiedades, buscar="", tipo="", ocupacion="", propietario=""):
    """Búsqueda sin distinguir mayúsculas ni tildes, y filtros del listado."""
    if buscar:
        texto = Unaccent(Value(buscar))
        propiedades = propiedades.annotate(
            _texto=Unaccent(
                Concat(
                    F("codigo"), Value(" "), F("direccion"), Value(" "), F("identificador_unidad"),
                    Value(" "), Coalesce(F("titular_nombre"), Value("")),
                    output_field=CharField(),
                )
            )
        ).filter(_texto__icontains=texto)
    if tipo:
        propiedades = propiedades.filter(tipo=tipo)
    if ocupacion:
        propiedades = propiedades.filter(ocupacion=ocupacion)
    if propietario.isdigit():
        propiedades = propiedades.filter(titular_id=int(propietario))
    return propiedades
