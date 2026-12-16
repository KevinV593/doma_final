from decimal import Decimal

from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone

from usuarios.models import Rol, Usuario

from .models import Propiedad, TipoPropiedad


class TitularChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, usuario):
        return f"{usuario.get_full_name()} · {usuario.cedula}"


class PropiedadForm(forms.ModelForm):
    """Datos del alta (RF-01 a RF-04). El Administrador además elige al titular (RF-07)."""

    tipo = forms.ChoiceField(
        label="Tipo de propiedad", choices=[("", "Selecciona el tipo"), *TipoPropiedad.choices],
        error_messages={"required": "Selecciona el tipo de propiedad."},
    )
    superficie_m2 = forms.DecimalField(
        label="Superficie (m²)", max_digits=12, decimal_places=2, min_value=Decimal("0.01"),
        error_messages={"min_value": "La superficie debe ser mayor que cero."},
    )
    valor_adquisicion = forms.DecimalField(
        label="Valor de adquisición (USD)", max_digits=14, decimal_places=2, min_value=Decimal("0"),
        error_messages={"min_value": "El valor no puede ser negativo."},
    )

    class Meta:
        model = Propiedad
        fields = ["tipo", "direccion", "es_unidad", "identificador_unidad", "superficie_m2", "valor_adquisicion", "anio_adquisicion"]
        labels = {
            "direccion": "Dirección",
            "es_unidad": "Es una unidad dentro de un edificio o conjunto",
            "identificador_unidad": "Identificador de la unidad",
            "anio_adquisicion": "Año de adquisición",
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        anio = timezone.localdate().year
        campo_anio = self.fields["anio_adquisicion"]
        campo_anio.validators += [
            MinValueValidator(1900, "El año debe ser 1900 o posterior."),
            MaxValueValidator(anio, f"El año no puede ser posterior a {anio}."),
        ]
        campo_anio.widget.attrs.update(min="1900", max=str(anio))
        # Atributos HTML sin formato local (el navegador espera punto decimal).
        self.fields["superficie_m2"].widget.attrs.update(min="0.01", step="0.01")
        self.fields["valor_adquisicion"].widget.attrs.update(min="0", step="0.01")
        self.fields["identificador_unidad"].required = False
        if usuario.rol == Rol.ADMINISTRADOR:
            self.fields["titular"] = TitularChoiceField(
                label="Propietario registrado (nombre · cédula)",
                queryset=Usuario.objects.filter(rol=Rol.PROPIETARIO, is_active=True).order_by("first_name", "last_name"),
                empty_label="Selecciona un propietario",
                error_messages={"required": "Selecciona al titular de la propiedad."},
            )

    def clean_direccion(self):
        return " ".join(self.cleaned_data["direccion"].split())

    def clean(self):
        datos = super().clean()
        identificador = " ".join((datos.get("identificador_unidad") or "").split())
        if datos.get("es_unidad"):
            if not identificador:
                self.add_error("identificador_unidad", "Indica el número o identificador de la unidad, por ejemplo «4B».")
        else:
            identificador = ""
        datos["identificador_unidad"] = identificador
        self.instance.identificador_unidad = identificador
        return datos

    @property
    def titular(self):
        return self.cleaned_data["titular"] if "titular" in self.fields else self.usuario


class EditarPropiedadForm(PropiedadForm):
    """Edición (RF-11): mismas validaciones del alta. El tipo queda fijo después del alta (D-17)."""

    class Meta(PropiedadForm.Meta):
        fields = ["direccion", "es_unidad", "identificador_unidad", "superficie_m2", "valor_adquisicion", "anio_adquisicion"]

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, usuario=usuario, **kwargs)
        del self.fields["tipo"]
        self.fields.pop("titular", None)


class CambioTitularForm(forms.Form):
    """Titular entrante (RF-14): un Propietario con cuenta activa, distinto del titular saliente."""

    titular = TitularChoiceField(
        label="Nuevo titular (propietario registrado)",
        queryset=Usuario.objects.none(),
        empty_label="Selecciona un propietario",
        error_messages={"required": "Selecciona al titular entrante.", "invalid_choice": "Selecciona un propietario válido."},
    )

    def __init__(self, *args, saliente, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["titular"].queryset = (
            Usuario.objects.filter(rol=Rol.PROPIETARIO, is_active=True)
            .exclude(pk=saliente.pk)
            .order_by("first_name", "last_name")
        )
