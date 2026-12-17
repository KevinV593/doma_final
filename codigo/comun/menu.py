"""Datos del menú lateral."""
from contratos.models import AdministradorExterno
from usuarios.models import Rol


def menu(request):
    """Comisiones solo aparece cuando ya hay administradores externos registrados."""
    usuario = getattr(request, "user", None)
    if not usuario or not usuario.is_authenticated or usuario.rol not in (Rol.ADMINISTRADOR, Rol.CONTADOR):
        return {}
    return {"menu_comisiones": AdministradorExterno.objects.exists()}
