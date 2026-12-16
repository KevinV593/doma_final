from decimal import Decimal

from django import forms
from django.db.models.functions import Lower

from .models import Bien, EstadoConservacion, Zona


class ZonaForm(forms.ModelForm):
    """Crear o renombrar una zona (RF-22, RF-26). Nombre único por inventario sin distinguir mayúsculas."""

    class Meta:
        model = Zona
        fields = ["nombre"]
        labels = {"nombre": "Nombre de la zona"}

    def __init__(self, *args, inventario, **kwargs):
        super().__init__(*args, **kwargs)
        self.inventario = inventario
        self.fields["nombre"].error_messages["required"] = "Escribe o elige el nombre de la zona."

    def clean_nombre(self):
        nombre = " ".join(self.cleaned_data["nombre"].split())
        repetidas = Zona.objects.annotate(n=Lower("nombre")).filter(inventario=self.inventario, n=nombre.lower())
        if self.instance.pk:
            repetidas = repetidas.exclude(pk=self.instance.pk)
        if repetidas.exists():
            raise forms.ValidationError("Ya existe una zona con ese nombre en esta propiedad.")
        return nombre

    def save(self, commit=True):
        self.instance.inventario = self.inventario
        return super().save(commit)


class BienForm(forms.ModelForm):
    """Alta y edición de un bien (RF-23, RF-25). Los atributos llegan como pares nombre/valor."""

    cantidad = forms.IntegerField(
        label="Cantidad", min_value=1, error_messages={"min_value": "La cantidad debe ser un número entero mayor que cero."}
    )
    valor_unitario = forms.DecimalField(
        label="Valor unitario (USD)", max_digits=14, decimal_places=2, min_value=Decimal("0"),
        error_messages={"min_value": "El valor no puede ser negativo."},
    )
    estado_conservacion = forms.ChoiceField(
        label="Estado de conservación", choices=[("", "Selecciona el estado"), *EstadoConservacion.choices],
        error_messages={"required": "Selecciona el estado de conservación."},
    )

    class Meta:
        model = Bien
        fields = ["nombre", "zona", "cantidad", "estado_conservacion", "valor_unitario"]
        labels = {"nombre": "Nombre del bien", "zona": "Zona"}

    def __init__(self, *args, inventario, **kwargs):
        super().__init__(*args, **kwargs)
        self.inventario = inventario
        self.fields["zona"].queryset = inventario.zonas.order_by("nombre")
        self.fields["zona"].empty_label = "Sin zona"
        self.fields["zona"].required = False
        self.fields["cantidad"].widget.attrs.update(min="1", step="1")
        self.fields["valor_unitario"].widget.attrs.update(min="0", step="0.01")
        self.fields["nombre"].error_messages["required"] = "Escribe el nombre del bien."
        self.atributos = list(self.instance.atributos.items()) if self.instance.pk else []
        self.errores_atributos = []

    def clean_nombre(self):
        return " ".join(self.cleaned_data["nombre"].split())

    def clean(self):
        datos = super().clean()
        if self.data:
            nombres = self.data.getlist("atributo_nombre")
            valores = self.data.getlist("atributo_valor")
            atributos, vistos = [], set()
            for nombre, valor in zip(nombres, valores):
                nombre, valor = " ".join(nombre.split()), " ".join(valor.split())
                if not nombre and not valor:
                    continue
                if not nombre or not valor:
                    self.errores_atributos.append("Cada atributo necesita nombre y valor.")
                elif nombre.lower() in vistos:
                    self.errores_atributos.append(f"El atributo «{nombre}» está repetido.")
                else:
                    vistos.add(nombre.lower())
                atributos.append((nombre, valor))
            self.atributos = atributos
            if self.errores_atributos:
                raise forms.ValidationError(self.errores_atributos[0])
        return datos

    def save(self, commit=True):
        self.instance.inventario = self.inventario
        self.instance.atributos = dict(self.atributos)
        return super().save(commit)
