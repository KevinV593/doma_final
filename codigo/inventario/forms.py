from decimal import Decimal

from django import forms
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from comun.archivos import validar_pdf

from .models import Afecta, Bien, EstadoConservacion, Incidencia, Zona, Responsable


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


class IncidenciaForm(forms.ModelForm):
    """Registro (RF-41 a RF-43) y edición (RF-46) de una incidencia. La factura PDF es opcional."""

    factura_archivo = forms.FileField(label="Factura en PDF", required=False)
    factura_token = forms.CharField(required=False, widget=forms.HiddenInput)
    monto_danio = forms.DecimalField(
        label="Monto del daño", required=False, max_digits=14, decimal_places=2, min_value=0,
        error_messages={"invalid": "Ingresa un monto válido.", "min_value": "El monto no puede ser negativo.",
                        "max_decimal_places": "Usa como máximo dos decimales."},
    )

    class Meta:
        model = Incidencia
        fields = ["fecha_ocurrencia", "descripcion", "afecta", "bien", "responsable", "monto_danio"]
        labels = {
            "fecha_ocurrencia": "Fecha en que ocurrió",
            "descripcion": "Descripción",
            "afecta": "Afectó a",
            "bien": "Bien afectado",
            "responsable": "¿Quién paga el daño?",
        }
        error_messages = {
            "fecha_ocurrencia": {"required": "Indica la fecha en que ocurrió.", "invalid": "Fecha no válida."},
            "descripcion": {"required": "Describe lo que ocurrió."},
            "afecta": {"required": "Indica si afectó al inmueble o a un bien."},
        }

    def __init__(self, *args, propiedad, adjunto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.propiedad = propiedad
        self.adjunto = adjunto
        self.instance.propiedad = propiedad
        bienes = Bien.objects.filter(inventario__propiedad=propiedad)
        # Bienes actuales del inventario y, al editar, el bien ya vinculado aunque se haya retirado (RF-42, RF-46).
        filtro = Q(retirado_en__isnull=True)
        if self.instance.bien_id:
            filtro |= Q(pk=self.instance.bien_id)
        self.fields["bien"].queryset = bienes.filter(filtro).select_related("zona").order_by("nombre")
        self.fields["bien"].required = False
        self.fields["bien"].empty_label = "Selecciona el bien"
        self.fields["bien"].label_from_instance = lambda b: (
            f"{b.nombre}{f' · {b.zona.nombre}' if b.zona_id else ''}{' (retirado)' if b.retirado_en else ''}"
        )
        self.fields["afecta"].widget = forms.RadioSelect(choices=Afecta.choices)
        self.fields["responsable"].required = False
        self.fields["responsable"].choices = [("", "Por definir"), *Responsable.choices]
        self.tiene_pagos = bool(self.instance.pk) and self.instance.pagos.exists()

    def clean_fecha_ocurrencia(self):
        fecha = self.cleaned_data["fecha_ocurrencia"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de la incidencia no puede ser futura.")
        return fecha

    def clean_descripcion(self):
        return self.cleaned_data["descripcion"].strip()

    def clean_responsable(self):
        responsable = self.cleaned_data["responsable"]
        if self.tiene_pagos and responsable != self.instance.responsable:
            raise forms.ValidationError("Ya hay pagos registrados: no se puede cambiar quién paga.")
        return responsable

    def clean_factura_archivo(self):
        archivo = self.cleaned_data.get("factura_archivo")
        return validar_pdf(archivo) if archivo else None

    def clean(self):
        datos = super().clean()
        if datos.get("afecta") == Afecta.BIEN and not datos.get("bien") and "bien" not in self.errors:
            self.add_error("bien", "Selecciona el bien afectado.")
        if datos.get("afecta") == Afecta.INMUEBLE:
            datos["bien"] = None
        return datos

    def save(self, commit=True):
        self.instance.propiedad = self.propiedad
        self.instance.bien = self.cleaned_data.get("bien")
        return super().save(commit)


class AnularIncidenciaForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo de la anulación", max_length=500, widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Escribe el motivo de la anulación."},
    )

    def clean_motivo(self):
        return self.cleaned_data["motivo"].strip()
