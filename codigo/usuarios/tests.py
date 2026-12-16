from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction

from comun.pruebas import PruebaBase, crear_usuario
from usuarios.models import Rol, Usuario


class UsuariosYGruposTests(PruebaBase):
    def test_existen_los_tres_grupos(self):
        self.assertEqual(
            set(Group.objects.values_list("name", flat=True)), {"Administrador", "Propietario", "Contador"}
        )
        self.assertTrue(Group.objects.get(name="Contador").permissions.filter(codename="view_movimiento").exists())
        self.assertFalse(Group.objects.get(name="Contador").permissions.filter(codename="add_movimiento").exists())

    def test_el_usuario_queda_solo_en_el_grupo_de_su_rol(self):
        usuario = crear_usuario(Rol.CONTADOR)
        self.assertEqual(list(usuario.groups.values_list("name", flat=True)), ["Contador"])
        usuario.rol = Rol.PROPIETARIO
        usuario.save()
        self.assertEqual(list(usuario.groups.values_list("name", flat=True)), ["Propietario"])

    def test_inicia_sesion_con_cedula(self):
        self.assertEqual(Usuario.USERNAME_FIELD, "cedula")
        self.assertTrue(self.client.login(cedula=self.duenio.cedula, password="clave-de-prueba-123"))

    def test_cedula_de_10_digitos(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.create_user(cedula="12345", password="x", email="a@b.test",
                                        first_name="A", last_name="B", rol=Rol.CONTADOR)

    def test_superusuario_es_administrador(self):
        su = Usuario.objects.create_superuser(cedula="1799999999", password="x", email="su@b.test",
                                              first_name="A", last_name="B")
        self.assertEqual(su.rol, Rol.ADMINISTRADOR)
        self.assertTrue(su.groups.filter(name="Administrador").exists())
