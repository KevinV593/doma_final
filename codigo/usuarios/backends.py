from django.contrib.auth.backends import ModelBackend


class CedulaBackend(ModelBackend):
    """Autentica con cédula. Deja pasar cuentas inactivas solo para que el formulario
    muestre «cuenta no activa»; una cuenta inactiva nunca queda con la sesión abierta."""

    def user_can_authenticate(self, user):
        return True

    def get_user(self, user_id):
        usuario = super().get_user(user_id)
        return usuario if usuario and usuario.is_active else None
