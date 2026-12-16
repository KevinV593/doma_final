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
        terminado_en__isnull=True,  # un contrato terminado deja de estar vigente (RF-57)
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


def propiedades_consultables(usuario):
    """Ficha: además de las activas, las dadas de baja siguen disponibles para consulta histórica (RF-13).
    Administrador: todas. Propietario: aquellas de las que es titular vigente."""
    if usuario.rol == Rol.ADMINISTRADOR:
        return Propiedad.objects.all()
    if usuario.rol == Rol.PROPIETARIO:
        return Propiedad.objects.filter(titularidades__fin__isnull=True, titularidades__propietario=usuario)
    return Propiedad.objects.none()


def propiedades_de_baja(usuario):
    """Propiedades dadas de baja que el usuario puede consultar (RF-13)."""
    return propiedades_consultables(usuario).filter(estado=EstadoPropiedad.BAJA)


def contrato_vigente(propiedad, hoy=None):
    """Contrato que cubre el día indicado (impide la baja, RF-13)."""
    hoy = hoy or timezone.localdate()
    return (
        Contrato.objects.filter(propiedad=propiedad, fecha_inicio__lte=hoy, terminado_en__isnull=True)
        .filter(Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=hoy))
        .first()
    )


def historial_registrado(propiedad):
    """Lo que obliga a conservar la propiedad con su historial (RF-13). Vacío: se puede eliminar (RF-12)."""
    from finanzas.models import Movimiento, Periodo
    from inventario.models import Bien, Incidencia, Zona

    motivos = []
    if Contrato.objects.filter(propiedad=propiedad).exists():
        motivos.append("contratos")
    if Movimiento.objects.filter(propiedad=propiedad).exists() or Periodo.objects.filter(propiedad=propiedad).exists():
        motivos.append("movimientos financieros")
    if (
        Zona.objects.filter(inventario__propiedad=propiedad).exists()
        or Bien.objects.filter(inventario__propiedad=propiedad).exists()
    ):
        motivos.append("inventario registrado")
    if Incidencia.objects.filter(propiedad=propiedad).exists():
        motivos.append("incidencias")
    if propiedad.titularidades.count() > 1:
        motivos.append("titularidades anteriores")
    return motivos
