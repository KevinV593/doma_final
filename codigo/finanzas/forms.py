from django import forms

from comun.archivos import validar_pdf
from contratos.models import Contrato, Modalidad
from inventario.models import EstadoIncidencia, Incidencia, Responsable

from .consultas import periodo_cerrado
from .models import Movimiento, TipoMovimiento, primer_dia_del_mes


class MovimientoForm(forms.ModelForm):
    """Registro (RF-48, RF-49) y corrección (RF-51) de un ingreso o egreso."""

    comprobante_archivo = forms.FileField(label="Comprobante en PDF", required=False)
    comprobante_token = forms.CharField(required=False, widget=forms.HiddenInput)
    monto = forms.DecimalField(
        label="Monto", max_digits=14, decimal_places=2,
        error_messages={"required": "Ingresa el monto.", "invalid": "Ingresa un monto válido.",
                        "max_decimal_places": "Usa como máximo dos decimales."},
    )

    class Meta:
        model = Movimiento
        fields = ["tipo", "fecha", "concepto", "monto", "es_cobro_alquiler", "contrato", "incidencia"]
        labels = {"tipo": "Tipo", "fecha": "Fecha del cobro o pago", "concepto": "Concepto",
                  "es_cobro_alquiler": "Es un cobro de alquiler", "contrato": "Contrato"}
        error_messages = {
            "tipo": {"required": "Elige si es un ingreso o un egreso."},
            "fecha": {"required": "Ingresa la fecha del cobro o pago.", "invalid": "Fecha no válida."},
            "concepto": {"required": "Escribe el concepto."},
        }

    def __init__(self, *args, propiedad, adjunto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.propiedad = propiedad
        self.adjunto = adjunto
        self.instance.propiedad = propiedad
        self.mes_anterior = primer_dia_del_mes(self.instance.fecha) if self.instance.pk else None
        # Cobros de alquiler: contratos de renta fija o temporal de la misma propiedad (RF-48).
        self.fields["contrato"].queryset = (
            Contrato.objects.filter(propiedad=propiedad)
            .exclude(modalidad=Modalidad.ANTICRESIS)
            .select_related("inquilino", "administrador_externo")
            .order_by("-fecha_inicio")
        )
        self.fields["contrato"].required = False
        self.fields["contrato"].empty_label = "Selecciona el contrato"
        self.fields["contrato"].label_from_instance = lambda c: (
            f"{c.contraparte} · {c.get_modalidad_display()} · desde {c.fecha_inicio:%d/%m/%Y}"
        )
        # Pago del daño de una incidencia activa de la propiedad que ya indica quién paga.
        incidencias = Incidencia.objects.filter(propiedad=propiedad).exclude(responsable="")
        if not self.instance.incidencia_id:
            incidencias = incidencias.filter(estado=EstadoIncidencia.ACTIVA)
        self.fields["incidencia"].queryset = incidencias
        self.fields["incidencia"].required = False
        self.fields["incidencia"].widget = forms.HiddenInput()
        if self.instance.incidencia_id:
            self.fields["incidencia"].disabled = True  # un pago no se pasa a otra incidencia

    @property
    def incidencia_vinculada(self):
        if self.instance.incidencia_id:
            return self.instance.incidencia
        valor = self["incidencia"].value()
        return self.fields["incidencia"].queryset.filter(pk=valor).first() if str(valor or "").isdigit() else None

    @staticmethod
    def tipo_de_pago(incidencia):
        return TipoMovimiento.INGRESO if incidencia.responsable == Responsable.INQUILINO else TipoMovimiento.EGRESO

    def clean_concepto(self):
        return " ".join(self.cleaned_data["concepto"].split())

    def clean_monto(self):
        monto = self.cleaned_data["monto"]
        if monto <= 0:
            raise forms.ValidationError("El monto debe ser mayor que cero.")
        return monto

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        vigente = self.propiedad.titularidad_vigente
        if vigente and fecha < vigente.fecha_efectiva:
            raise forms.ValidationError(
                f"No puede ser anterior a la fecha efectiva de la titularidad vigente ({vigente.fecha_efectiva:%d/%m/%Y})."
            )
        if periodo_cerrado(self.propiedad, primer_dia_del_mes(fecha)):
            raise forms.ValidationError(f"El período de {fecha:%m/%Y} está cerrado: no admite movimientos.")
        return fecha

    def clean_comprobante_archivo(self):
        archivo = self.cleaned_data.get("comprobante_archivo")
        return validar_pdf(archivo) if archivo else None

    def clean(self):
        datos = super().clean()
        if datos.get("es_cobro_alquiler"):
            contrato = datos.get("contrato")
            if datos.get("tipo") == TipoMovimiento.EGRESO:
                self.add_error("tipo", "Un cobro de alquiler es un ingreso.")
            if not contrato and "contrato" not in self.errors:
                self.add_error("contrato", "Selecciona el contrato del cobro de alquiler.")
            elif contrato and datos.get("fecha") and datos["fecha"] < contrato.fecha_inicio:
                self.add_error("fecha", f"El contrato inicia el {contrato.fecha_inicio:%d/%m/%Y}: el cobro no puede ser anterior.")
        else:
            datos["contrato"] = None
        incidencia = datos.get("incidencia")
        if incidencia:
            if datos.get("es_cobro_alquiler"):
                self.add_error("es_cobro_alquiler", "El pago de una incidencia no es un cobro de alquiler.")
            if datos.get("tipo") and datos["tipo"] != self.tipo_de_pago(incidencia):
                self.add_error("tipo", f"Paga el {incidencia.get_responsable_display().lower()}: "
                                       f"se registra como {self.tipo_de_pago(incidencia).label.lower()}.")
        return datos

    def save(self, commit=True):
        self.instance.contrato = self.cleaned_data.get("contrato")
        self.instance.incidencia = self.cleaned_data.get("incidencia")
        return super().save(commit)
