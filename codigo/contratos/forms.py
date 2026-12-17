from django import forms
from django.db.models import Max

from comun.archivos import validar_pdf

from .models import PORCENTAJES_COMISION, Entrega, Modalidad, tipo_contraparte_de
from .servicios import (
    MENSAJE_SUPERPOSICION,
    bienes_actuales,
    contratos_superpuestos,
    sumar_meses,
)

FORMATO_FECHA = "%d/%m/%Y"


class _FormularioConPdf(forms.Form):
    """PDF notarizado: se valida el formato y el tamaño (RF-34, RF-40). Si ya se adjuntó en un paso anterior,
    llega el identificador del archivo en espera."""

    documento = forms.FileField(label="Contrato notarizado en PDF", required=False)
    documento_token = forms.CharField(required=False, widget=forms.HiddenInput)
    entrega = forms.ChoiceField(
        label="Entrega de bienes",
        choices=Entrega.choices,
        widget=forms.RadioSelect,
        error_messages={"required": "Indica si se entregan los bienes del inventario o si continúa sin entrega."},
    )

    def __init__(self, *args, propiedad, adjunto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.propiedad = propiedad
        self.adjunto = adjunto

    def clean_documento(self):
        archivo = self.cleaned_data.get("documento")
        if not archivo:
            return None
        return validar_pdf(archivo)

    def clean(self):
        datos = super().clean()
        if "documento" not in self.errors and not datos.get("documento") and not self.adjunto:
            self.add_error("documento", "Adjunta el contrato notarizado en PDF.")
        if datos.get("entrega") == Entrega.CON_ENTREGA and not bienes_actuales(self.propiedad).exists():
            self.add_error(
                "entrega", "La propiedad no tiene bienes en el inventario: solo puede continuar sin entrega de bienes."
            )
        return datos

    def _revisar_superposicion(self, inicio, fin, campo, excluir=None):
        if inicio and contratos_superpuestos(self.propiedad, inicio, fin, excluir=excluir).exists():
            self.add_error(campo, MENSAJE_SUPERPOSICION)


class ContratoForm(_FormularioConPdf):
    """Registro de un contrato desde la ficha de la propiedad (RF-31 a RF-37)."""

    modalidad = forms.ChoiceField(
        label="Modalidad",
        choices=[("", "Selecciona la modalidad"), *Modalidad.choices],
        error_messages={"required": "Selecciona la modalidad del contrato."},
    )
    porcentaje_comision = forms.TypedChoiceField(
        label="Comisión del administrador externo", required=False, coerce=int, empty_value=None,
        choices=[(p, f"{p} %") for p in PORCENTAJES_COMISION], widget=forms.RadioSelect,
        error_messages={"invalid_choice": "Elige 20 %%, 25 %% o 30 %%."},
    )
    contraparte = forms.CharField(
        label="Nombre de la contraparte",
        max_length=150,
        error_messages={"required": "Selecciona una contraparte registrada o escribe un nombre nuevo."},
    )
    fecha_inicio = forms.DateField(
        label="Fecha de inicio", error_messages={"required": "Ingresa la fecha de inicio.", "invalid": "Fecha no válida."}
    )
    fecha_fin = forms.DateField(
        label="Fecha de fin", required=False, error_messages={"invalid": "Fecha no válida."}
    )
    monto_anticresis = forms.DecimalField(
        label="Monto inicial", required=False, max_digits=14, decimal_places=2,
        error_messages={"invalid": "Ingresa un monto válido.", "max_decimal_places": "Usa como máximo dos decimales."},
    )
    plazo_meses = forms.IntegerField(
        label="Plazo", required=False, error_messages={"invalid": "Ingresa un número entero de meses."}
    )

    def clean_contraparte(self):
        return " ".join(self.cleaned_data["contraparte"].split())

    def clean(self):
        datos = super().clean()
        inicio = datos.get("fecha_inicio")
        # El tipo de contraparte no se elige: lo define la modalidad.
        datos["tipo_contraparte"] = tipo_contraparte_de(datos.get("modalidad"))
        # La comisión solo existe en renta temporal (administrador externo) y ahí es obligatoria.
        if datos.get("modalidad") == Modalidad.RENTA_TEMPORAL:
            if datos.get("porcentaje_comision") is None and "porcentaje_comision" not in self.errors:
                self.add_error("porcentaje_comision", "Elige la comisión del administrador externo: 20 %, 25 % o 30 %.")
        else:
            datos["porcentaje_comision"] = None
        if datos.get("modalidad") == Modalidad.ANTICRESIS:
            monto, plazo = datos.get("monto_anticresis"), datos.get("plazo_meses")
            if monto is None and "monto_anticresis" not in self.errors:
                self.add_error("monto_anticresis", "Ingresa el monto inicial de la anticresis.")
            elif monto is not None and monto <= 0:
                self.add_error("monto_anticresis", "El monto debe ser mayor que cero.")
            if plazo is None and "plazo_meses" not in self.errors:
                self.add_error("plazo_meses", "Ingresa el plazo en meses.")
            elif plazo is not None and not 1 <= plazo <= 600:
                self.add_error("plazo_meses", "El plazo debe estar entre 1 y 600 meses.")
            # La fecha de fin pactada la calcula el sistema (RF-33, D-13).
            datos["fecha_fin"] = sumar_meses(inicio, plazo) if inicio and plazo and 1 <= plazo <= 600 else None
        else:
            datos["monto_anticresis"] = datos["plazo_meses"] = None
        fin = datos.get("fecha_fin")
        if inicio and fin and fin < inicio and "fecha_fin" not in self.errors:
            self.add_error("fecha_fin", "La fecha de fin no puede ser anterior a la fecha de inicio.")
        elif not self.errors.get("fecha_inicio") and not self.errors.get("fecha_fin"):
            self._revisar_superposicion(inicio, fin, "fecha_inicio")
        return datos


class VersionForm(_FormularioConPdf):
    """Renovación o modificación: nueva versión del PDF desde una fecha efectiva (RF-40)."""

    fecha_efectiva = forms.DateField(
        label="Surte efecto desde",
        error_messages={"required": "Indica desde qué fecha surte efecto.", "invalid": "Fecha no válida."},
    )
    fecha_fin = forms.DateField(
        label="Nueva fecha de fin", required=False, error_messages={"invalid": "Fecha no válida."}
    )

    def __init__(self, *args, contrato, **kwargs):
        super().__init__(*args, propiedad=contrato.propiedad, **kwargs)
        self.contrato = contrato
        self.ultima_fecha = contrato.versiones.aggregate(f=Max("fecha_efectiva"))["f"]

    def clean(self):
        datos = super().clean()
        efectiva, fin = datos.get("fecha_efectiva"), datos.get("fecha_fin")
        if efectiva and self.ultima_fecha and efectiva <= self.ultima_fecha:
            self.add_error(
                "fecha_efectiva",
                f"Debe ser posterior a la fecha efectiva de la versión anterior ({self.ultima_fecha.strftime(FORMATO_FECHA)}).",
            )
        fin_resultante = fin or self.contrato.fecha_fin
        if efectiva and fin and fin < efectiva:
            self.add_error("fecha_fin", "La nueva fecha de fin no puede ser anterior a la fecha efectiva.")
        elif efectiva and fin_resultante and efectiva > fin_resultante and not self.errors.get("fecha_efectiva"):
            self.add_error(
                "fecha_efectiva",
                "Es posterior al fin del contrato: indica la nueva fecha de fin de la renovación.",
            )
        elif fin and not self.errors:
            self._revisar_superposicion(self.contrato.fecha_inicio, fin, "fecha_fin", excluir=self.contrato)
        return datos
