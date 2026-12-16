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


from django.urls import reverse


class AccesoTests(PruebaBase):
    def test_pagina_de_inicio_de_sesion(self):
        r = self.client.get(reverse("usuarios:iniciar_sesion"))
        self.assertContains(r, "Cédula")
        self.assertContains(r, "Registrar")
        self.assertNotContains(r, "Correo electrónico")

    def test_ingresa_con_cedula(self):
        r = self.client.post(reverse("usuarios:iniciar_sesion"),
                             {"username": self.duenio.cedula, "password": "clave-de-prueba-123"})
        self.assertRedirects(r, reverse("inicio"), fetch_redirect_response=False)

    def test_datos_incorrectos(self):
        r = self.client.post(reverse("usuarios:iniciar_sesion"), {"username": self.duenio.cedula, "password": "mal"})
        self.assertContains(r, "La cédula o la contraseña son incorrectas")

    def test_inicio_exige_sesion(self):
        r = self.client.get(reverse("inicio"))
        self.assertRedirects(r, reverse("usuarios:iniciar_sesion") + "?next=/")

    def test_registro_crea_propietario_inactivo(self):
        r = self.client.post(reverse("usuarios:registrar"), {
            "cedula": "1712345678", "first_name": "Ana", "last_name": "Ruiz", "email": "ana@ejemplo.test",
            "password1": "UnaClaveSegura-2026", "password2": "UnaClaveSegura-2026", "rol": "administrador"})
        self.assertRedirects(r, reverse("usuarios:iniciar_sesion"))
        nuevo = Usuario.objects.get(cedula="1712345678")
        self.assertEqual(nuevo.rol, Rol.PROPIETARIO)
        self.assertFalse(nuevo.is_active)
        self.assertTrue(nuevo.groups.filter(name="Propietario").exists())
        r = self.client.post(reverse("usuarios:iniciar_sesion"),
                             {"username": "1712345678", "password": "UnaClaveSegura-2026"})
        self.assertContains(r, "todavía no está activa")
        nuevo.is_active = True
        nuevo.save()
        r = self.client.post(reverse("usuarios:iniciar_sesion"),
                             {"username": "1712345678", "password": "UnaClaveSegura-2026"})
        self.assertRedirects(r, reverse("inicio"), fetch_redirect_response=False)

    def test_registro_rechaza_cedula_invalida(self):
        r = self.client.post(reverse("usuarios:registrar"), {
            "cedula": "12", "first_name": "Ana", "last_name": "Ruiz", "email": "ana@ejemplo.test",
            "password1": "UnaClaveSegura-2026", "password2": "UnaClaveSegura-2026"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Usuario.objects.filter(cedula="12").exists())
