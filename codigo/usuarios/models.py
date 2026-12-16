from django.contrib.auth.models import AbstractUser, BaseUserManager, Group
from django.core.validators import RegexValidator
from django.db import models, transaction


class Rol(models.TextChoices):
    ADMINISTRADOR = "administrador", "Administrador"
    PROPIETARIO = "propietario", "Propietario"
    CONTADOR = "contador", "Contador"


# Nombre del grupo de Django que corresponde a cada rol.
GRUPO_POR_ROL = {
    Rol.ADMINISTRADOR: "Administrador",
    Rol.PROPIETARIO: "Propietario",
    Rol.CONTADOR: "Contador",
}


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def _crear(self, cedula, password, **extra):
        if not cedula:
            raise ValueError("La cédula es obligatoria.")
        extra["email"] = self.normalize_email(extra.get("email", ""))
        usuario = self.model(cedula=cedula, **extra)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_user(self, cedula, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._crear(cedula, password, **extra)

    def create_superuser(self, cedula, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("rol", Rol.ADMINISTRADOR)
        return self._crear(cedula, password, **extra)


class Usuario(AbstractUser):
    """Usuario del sistema. Inicia sesión con su cédula."""

    username = None
    cedula = models.CharField(
        "cédula",
        max_length=10,
        unique=True,
        validators=[RegexValidator(r"^\d{10}$", "La cédula debe tener 10 dígitos.")],
    )
    email = models.EmailField("correo", unique=True)
    first_name = models.CharField("nombres", max_length=150)
    last_name = models.CharField("apellidos", max_length=150)
    rol = models.CharField(max_length=13, choices=Rol.choices)

    USERNAME_FIELD = "cedula"
    REQUIRED_FIELDS = ["email", "first_name", "last_name"]

    objects = UsuarioManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rol__in=Rol.values), name="usuario_rol_valido"
            ),
            models.CheckConstraint(
                condition=models.Q(cedula__regex=r"^[0-9]{10}$"), name="usuario_cedula_10_digitos"
            ),
        ]

    def __str__(self):
        return f"{self.get_full_name()} ({self.cedula})"

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)
            self.sincronizar_grupo()

    def sincronizar_grupo(self):
        """Deja al usuario solo en el grupo de su rol, para que rol y grupo no se contradigan."""
        grupo = Group.objects.filter(name=GRUPO_POR_ROL.get(self.rol)).first()
        if grupo is None:
            return
        otros = self.groups.filter(name__in=GRUPO_POR_ROL.values()).exclude(pk=grupo.pk)
        self.groups.remove(*otros)
        self.groups.add(grupo)
