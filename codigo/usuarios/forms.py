from django import forms
from django.contrib.auth.forms import AuthenticationForm


class InicioSesionForm(AuthenticationForm):
    """Inicio de sesión con cédula y contraseña."""

    error_messages = {
        "invalid_login": "La cédula o la contraseña son incorrectas",
        "inactive": "Tu cuenta todavía no está activa. Comunícate con el Administrador.",
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].label = "Cédula"
        self.fields["username"].max_length = 10

    def clean_username(self):
        return (self.cleaned_data.get("username") or "").strip()


from django.contrib.auth.forms import BaseUserCreationForm

from .models import Rol, Usuario


class RegistroForm(BaseUserCreationForm):
    """Registro público: siempre con rol Propietario y cuenta inactiva hasta que el Administrador la active."""

    class Meta:
        model = Usuario
        fields = ("cedula", "first_name", "last_name", "email")
        labels = {"cedula": "Cédula", "first_name": "Nombres", "last_name": "Apellidos", "email": "Correo electrónico"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Contraseña"
        self.fields["password2"].label = "Confirmar contraseña"
        self.fields["password2"].help_text = ""

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.rol = Rol.PROPIETARIO
        usuario.is_active = False
        if commit:
            usuario.save()
        return usuario
