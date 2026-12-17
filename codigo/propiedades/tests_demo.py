from io import StringIO

from django.core.management import call_command

from comun.pruebas import PruebaBase, crear_usuario
from contratos.models import Contrato
from finanzas.models import LiquidacionComision, Periodo
from inventario.models import Bien, Incidencia
from propiedades.models import EstadoPropiedad, Propiedad
from usuarios.models import Rol, Usuario


class CargarDemoTests(PruebaBase):
    def test_carga_los_escenarios_y_no_duplica(self):
        crear_usuario(Rol.ADMINISTRADOR)
        salida = StringIO()
        call_command("cargar_demo", stdout=salida)
        self.assertIn("Datos de demostración cargados", salida.getvalue())
        self.assertEqual(Propiedad.objects.count(), 10)
        self.assertEqual(Propiedad.objects.filter(estado=EstadoPropiedad.BAJA).count(), 1)
        self.assertEqual(Usuario.objects.filter(rol=Rol.PROPIETARIO, is_active=False, last_login__isnull=True).count(), 1)
        self.assertEqual(Contrato.objects.filter(terminado_en__isnull=False).count(), 1)
        self.assertTrue(Contrato.objects.filter(versiones__numero=2).exists())
        self.assertTrue(Bien.objects.filter(retirado_en__isnull=False).exists())
        self.assertTrue(Bien.objects.exclude(fotografia="").exists())
        self.assertEqual(Incidencia.objects.filter(estado="anulada").count(), 1)
        self.assertEqual(LiquidacionComision.objects.count(), 9)
        self.assertEqual(Periodo.objects.filter(cerrado_en__isnull=False).count(), 16)
        self.assertEqual(Propiedad.objects.filter(titularidades__fin__isnull=False).distinct().count(), 1)

        salida = StringIO()
        call_command("cargar_demo", stdout=salida)
        self.assertIn("ya están cargados", salida.getvalue())
        self.assertEqual(Propiedad.objects.count(), 10)
