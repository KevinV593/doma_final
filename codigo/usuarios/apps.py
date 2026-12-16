from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsuariosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "usuarios"

    def ready(self):
        from .grupos import crear_grupos

        # Se ejecuta después de que Django crea los permisos de todos los modelos.
        post_migrate.connect(crear_grupos, dispatch_uid="usuarios_crear_grupos")
