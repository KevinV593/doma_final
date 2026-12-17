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


from django.contrib.auth.forms import SetPasswordForm


class _DatosPropietario:
    """Normaliza nombres y correo como en el registro público."""

    def clean_first_name(self):
        return " ".join(self.cleaned_data["first_name"].split())

    def clean_last_name(self):
        return " ".join(self.cleaned_data["last_name"].split())

    def clean_email(self):
        correo = self.cleaned_data["email"].strip().lower()
        otros = Usuario.objects.filter(email__iexact=correo)
        if self.instance.pk:
            otros = otros.exclude(pk=self.instance.pk)
        if otros.exists():
            raise forms.ValidationError("Ya existe una cuenta con este correo.")
        return correo


class NuevoPropietarioForm(_DatosPropietario, RegistroForm):
    """Alta de un propietario por el Administrador: la cuenta queda activa de inmediato."""

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.is_active = True
        if commit:
            usuario.save()
        return usuario


class EditarPropietarioForm(_DatosPropietario, forms.ModelForm):
    """Nombres, apellidos y correo. La cédula no cambia porque es el usuario de ingreso."""

    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "email")
        labels = {"first_name": "Nombres", "last_name": "Apellidos", "email": "Correo electrónico"}


class NuevaClaveForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Nueva contraseña"
        self.fields["new_password1"].help_text = ""
        self.fields["new_password2"].label = "Confirmar contraseña"
