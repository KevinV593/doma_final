from django import forms
from django.db.models import Max

from comun.archivos import validar_pdf

from .models import AdministradorExterno, Entrega, Inquilino, Modalidad, TipoContraparte, normalizar_nombre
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
    tipo_contraparte = forms.ChoiceField(
        label="Tipo de contraparte",
        choices=TipoContraparte.choices,
        widget=forms.RadioSelect,
        error_messages={"required": "Elige si la contraparte es un inquilino o un administrador externo."},
    )
    # Las contrapartes se reutilizan entre contratos y propiedades (RF-32): se elige una registrada del tipo
    # indicado o se escribe el nombre de una nueva.
    inquilino_registrado = forms.ChoiceField(label="Inquilino", required=False)
    administrador_registrado = forms.ChoiceField(label="Administrador externo", required=False)
    contraparte = forms.CharField(label="Nombre", max_length=150, required=False)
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

    NUEVA = "nueva"
    REGISTRADAS = {
        TipoContraparte.INQUILINO: ("inquilino_registrado", Inquilino, "un inquilino", "del nuevo inquilino"),
        TipoContraparte.ADMINISTRADOR_EXTERNO: (
            "administrador_registrado", AdministradorExterno, "un administrador externo", "del nuevo administrador externo",
        ),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo, modelo, texto, _ in self.REGISTRADAS.values():
            opciones = [(str(pk), nombre) for pk, nombre in modelo.objects.order_by("nombre").values_list("pk", "nombre")]
            self.fields[campo].choices = [("", f"Selecciona {texto}"), *opciones, (self.NUEVA, "+ Registrar uno nuevo")]
            self.fields[campo].error_messages["invalid_choice"] = "La contraparte elegida ya no está registrada."
            # Sin registradas de ese tipo, el formulario parte directamente de «nuevo».
            if not opciones and not self.is_bound:
                self.initial.setdefault(campo, self.NUEVA)

    # Apoyo para la plantilla: qué lista y qué campo de nombre se ven al abrir la ventana.
    @property
    def es_externo(self):
        return self["tipo_contraparte"].value() == TipoContraparte.ADMINISTRADOR_EXTERNO

    @property
    def contraparte_campos(self):
        return [(self[campo], tipo.value) for tipo, (campo, *_) in self.REGISTRADAS.items()]

    @property
    def muestra_nueva(self):
        tipo = TipoContraparte.ADMINISTRADOR_EXTERNO if self.es_externo else TipoContraparte.INQUILINO
        elegido = self[self.REGISTRADAS[tipo][0]].value()
        return elegido == self.NUEVA

    def clean_contraparte(self):
        return " ".join(self.cleaned_data["contraparte"].split())

    def _limpiar_contraparte(self, datos):
        tipo = datos.get("tipo_contraparte")
        if tipo not in self.REGISTRADAS:
            return
        campo, modelo, texto, del_nuevo = self.REGISTRADAS[tipo]
        # La lista del otro tipo no se usa: no debe impedir el registro.
        for otro, *_ in self.REGISTRADAS.values():
            if otro != campo:
                self.errors.pop(otro, None)
        if campo in self.errors:
            return
        elegido = datos.get(campo)
        nombre = datos.get("contraparte")
        datos["contraparte_nueva"] = False
        if elegido and elegido != self.NUEVA:
            datos["contraparte"] = modelo.objects.get(pk=elegido).nombre
        elif elegido == self.NUEVA and nombre:
            # Si el nombre coincide con una registrada del mismo tipo, se reutiliza esa (RF-32).
            existente = modelo.objects.filter(nombre_normalizado=normalizar_nombre(nombre)).first()
            if existente:
                datos["contraparte"] = existente.nombre
            else:
                datos["contraparte_nueva"] = True
        elif elegido == self.NUEVA:
            self.add_error("contraparte", f"Escribe el nombre {del_nuevo}.")
        else:
            self.add_error(campo, f"Selecciona {texto} registrado o elige «Registrar uno nuevo».")

    def clean(self):
        datos = super().clean()
        self._limpiar_contraparte(datos)
        inicio = datos.get("fecha_inicio")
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
