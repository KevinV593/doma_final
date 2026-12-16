from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib import messages
from django.shortcuts import redirect, render

from .forms import InicioSesionForm, RegistroForm
from .models import Rol


class IniciarSesionView(LoginView):
    template_name = "usuarios/iniciar_sesion.html"
    authentication_form = InicioSesionForm
    redirect_authenticated_user = True


class CerrarSesionView(LogoutView):
    pass


@login_required
def inicio(request):
    """Administrador y Propietario entran a su listado de propiedades; el Contador, a los movimientos."""
    if request.user.rol in (Rol.ADMINISTRADOR, Rol.PROPIETARIO):
        return redirect("propiedades:listado")
    if request.user.rol == Rol.CONTADOR:
        return redirect("finanzas:movimientos")
    return render(request, "inicio.html")


def registrar(request):
    """Registro público de Propietarios (cuenta inactiva hasta que el Administrador la active)."""
    if request.user.is_authenticated:
        return redirect("inicio")
    form = RegistroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Tu cuenta fue creada. Podrás ingresar cuando el Administrador la active.")
        return redirect("usuarios:iniciar_sesion")
    return render(request, "usuarios/registrar.html", {"form": form})
