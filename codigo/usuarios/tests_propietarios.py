from django.urls import reverse

from comun.pruebas import PruebaBase, crear_propiedad, crear_usuario
from usuarios.models import Rol, Usuario


class ModuloPropietariosTests(PruebaBase):
    def setUp(self):
        self.admin = crear_usuario(Rol.ADMINISTRADOR)
        self.duenio = crear_usuario()
        self.pendiente = crear_usuario()
        self.pendiente.is_active = False
        self.pendiente.save()
        self.client.force_login(self.admin)

    def u(self, nombre, *args):
        return reverse(f"propietarios:{nombre}", args=args)

    def test_solo_el_administrador_entra(self):
        for rol in (Rol.PROPIETARIO, Rol.CONTADOR):
            self.client.force_login(crear_usuario(rol))
            self.assertEqual(self.client.get(self.u("listado")).status_code, 403)
            self.assertEqual(self.client.post(self.u("activar", self.pendiente.pk)).status_code, 403)
        self.pendiente.refresh_from_db()
        self.assertFalse(self.pendiente.is_active)

    def test_menu_muestra_propietarios_solo_al_administrador(self):
        self.assertContains(self.client.get(reverse("propiedades:listado")), self.u("listado"))
        self.client.force_login(self.duenio)
        self.assertNotContains(self.client.get(reverse("propiedades:listado")), self.u("listado"))

    def test_listado_solo_propietarios_con_estado_y_propiedades(self):
        crear_propiedad(self.admin, self.duenio)
        r = self.client.get(self.u("listado"))
        self.assertContains(r, self.duenio.cedula)
        self.assertContains(r, self.pendiente.cedula)
        self.assertNotContains(r, f"Cédula {self.admin.cedula}")
        self.assertContains(r, "Hay 1 cuenta pendiente de activar.")
        self.assertEqual(next(u for u in r.context["pagina"] if u.pk == self.duenio.pk).num_propiedades, 1)

    def test_filtros_y_busqueda_sin_tildes(self):
        self.duenio.first_name = "José"
        self.duenio.save()
        r = self.client.get(self.u("listado"), {"estado": "pendiente"})
        self.assertEqual([u.pk for u in r.context["pagina"]], [self.pendiente.pk])
        r = self.client.get(self.u("listado"), {"buscar": "jose"})
        self.assertEqual([u.pk for u in r.context["pagina"]], [self.duenio.pk])

    def test_activar_y_desactivar(self):
        self.client.post(self.u("activar", self.pendiente.pk))
        self.pendiente.refresh_from_db()
        self.assertTrue(self.pendiente.is_active)
        crear_propiedad(self.admin, self.duenio)
        r = self.client.get(self.u("listado"), {"desactivar": self.duenio.pk})
        self.assertContains(r, "Tiene 1 propiedad a su nombre")
        self.client.post(self.u("desactivar", self.duenio.pk))
        self.duenio.refresh_from_db()
        self.assertFalse(self.duenio.is_active)
        self.assertEqual(self.duenio.titularidades.filter(fin__isnull=True).count(), 1)

    def test_propietario_desactivado_pierde_la_sesion(self):
        cliente = self.client_class()
        cliente.force_login(self.duenio)
        self.assertEqual(cliente.get(reverse("propiedades:listado")).status_code, 200)
        self.client.post(self.u("desactivar", self.duenio.pk))
        self.assertEqual(cliente.get(reverse("propiedades:listado")).status_code, 302)

    def test_no_gestiona_otros_roles(self):
        contador = crear_usuario(Rol.CONTADOR)
        self.assertEqual(self.client.post(self.u("desactivar", contador.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.u("desactivar", self.admin.pk)).status_code, 404)

    def test_nuevo_propietario_queda_activo(self):
        r = self.client.post(self.u("nuevo"), {
            "cedula": "1712345678", "first_name": "  Ana  María ", "last_name": "Torres", "email": "Ana@Correo.test",
            "password1": "una-clave-segura-2026", "password2": "una-clave-segura-2026",
        })
        self.assertEqual(r.status_code, 302)
        nuevo = Usuario.objects.get(cedula="1712345678")
        self.assertEqual((nuevo.rol, nuevo.is_active, nuevo.first_name, nuevo.email),
                         (Rol.PROPIETARIO, True, "Ana María", "ana@correo.test"))
        self.assertTrue(nuevo.groups.filter(name="Propietario").exists())
        self.assertTrue(self.client_class().login(username="1712345678", password="una-clave-segura-2026"))

    def test_nuevo_con_errores_reabre_la_ventana(self):
        r = self.client.post(self.u("nuevo"), {
            "cedula": "123", "first_name": "A", "last_name": "B", "email": self.duenio.email.upper(),
            "password1": "x", "password2": "y",
        })
        self.assertEqual(r.context["ventana"], "nuevo")
        self.assertContains(r, "Ya existe una cuenta con este correo.")
        self.assertEqual(Usuario.objects.filter(rol=Rol.PROPIETARIO).count(), 2)

    def test_editar_datos_sin_cambiar_cedula(self):
        self.client.post(self.u("editar", self.duenio.pk), {
            "first_name": "Laura", "last_name": "Gómez", "email": "laura@nuevo.test", "cedula": "0999999999",
        })
        self.duenio.refresh_from_db()
        self.assertEqual((self.duenio.first_name, self.duenio.email), ("Laura", "laura@nuevo.test"))
        self.assertNotEqual(self.duenio.cedula, "0999999999")

    def test_nueva_contrasena(self):
        self.client.post(self.u("clave", self.duenio.pk), {
            "new_password1": "otra-clave-segura-99", "new_password2": "otra-clave-segura-99",
        })
        self.assertTrue(self.client_class().login(username=self.duenio.cedula, password="otra-clave-segura-99"))
