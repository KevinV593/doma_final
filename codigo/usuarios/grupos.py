"""Grupos de Django por rol y sus permisos. Se crean o actualizan después de cada migrate."""
from django.contrib.auth.models import Group, Permission

from .models import GRUPO_POR_ROL, Rol

TODO = ("add", "change", "delete", "view")
VER = ("view",)

# app.modelo -> acciones permitidas, por rol.
PERMISOS = {
    Rol.ADMINISTRADOR: {
        "usuarios.usuario": TODO,
        "propiedades.propiedad": TODO,
        "propiedades.titularidad": TODO,
        "inventario.inventario": TODO,
        "inventario.zona": TODO,
        "inventario.bien": TODO,
        "inventario.incidencia": TODO,
        "contratos.inquilino": TODO,
        "contratos.administradorexterno": TODO,
        "contratos.contrato": TODO,
        "contratos.versioncontrato": TODO,
        "finanzas.periodo": TODO,
        "finanzas.movimiento": TODO,
        "finanzas.liquidacioncomision": TODO,
    },
    Rol.PROPIETARIO: {
        "propiedades.propiedad": TODO,
        "propiedades.titularidad": VER,
        "inventario.inventario": TODO,
        "inventario.zona": TODO,
        "inventario.bien": TODO,
        "inventario.incidencia": TODO,
        "contratos.inquilino": ("add", "view"),
        "contratos.administradorexterno": ("add", "view"),
        "contratos.contrato": ("add", "change", "view"),
        "contratos.versioncontrato": ("add", "view"),
        "finanzas.periodo": VER,
        "finanzas.movimiento": TODO,
        "finanzas.liquidacioncomision": VER,
    },
    Rol.CONTADOR: {
        "propiedades.propiedad": VER,
        "contratos.contrato": VER,
        "finanzas.periodo": VER,
        "finanzas.movimiento": VER,
        "finanzas.liquidacioncomision": VER,
    },
}


def crear_grupos(**kwargs):
    for rol, modelos in PERMISOS.items():
        grupo, _ = Group.objects.get_or_create(name=GRUPO_POR_ROL[rol])
        permisos = []
        for etiqueta, acciones in modelos.items():
            app, modelo = etiqueta.split(".")
            for accion in acciones:
                permiso = Permission.objects.filter(
                    content_type__app_label=app, codename=f"{accion}_{modelo}"
                ).first()
                if permiso:
                    permisos.append(permiso)
        grupo.permissions.set(permisos)
