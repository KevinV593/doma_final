from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ("cedula",)
    list_display = ("cedula", "first_name", "last_name", "email", "rol", "is_active")
    list_filter = ("rol", "is_active")
    search_fields = ("cedula", "first_name", "last_name", "email")
    fieldsets = (
        (None, {"fields": ("cedula", "password")}),
        ("Datos personales", {"fields": ("first_name", "last_name", "email", "rol")}),
        ("Permisos", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Fechas", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("cedula", "first_name", "last_name", "email", "rol", "password1", "password2")}),
    )
