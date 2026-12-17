from datetime import date

from django.urls import reverse

from comun.pruebas import PruebaBase, crear_contrato, crear_propiedad, crear_usuario
from contratos.models import AdministradorExterno
from inventario.models import Bien, EstadoConservacion
from usuarios.models import Rol


class MenuYVistasGeneralesTests(PruebaBase):
    def setUp(self):
        self.admin = crear_usuario(Rol.ADMINISTRADOR)
        self.duenio = crear_usuario()
        self.otro = crear_usuario()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.ajena = crear_propiedad(self.admin, self.otro)
        crear_contrato(self.prop, self.admin, inicio=date(2026, 1, 1), fin=date(2029, 12, 31), nombre="Camila Valencia")
        crear_contrato(self.ajena, self.admin, inicio=date(2026, 1, 1), nombre="Pedro Ajeno")

    def test_menu_habilita_contratos_e_inventario(self):
        for usuario in (self.admin, self.duenio):
            self.client.force_login(usuario)
            r = self.client.get(reverse("propiedades:listado"))
            self.assertContains(r, reverse("contratos_resumen"))
            self.assertContains(r, reverse("inventario_resumen"))
            self.assertContains(r, 'deshabilitado" title="Disponible en un siguiente paso">\n  <svg viewBox="0 0 24 24"><path d="M4 4h16v16H4z')

    def test_comisiones_solo_con_administradores_externos(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("propiedades:listado")), reverse("finanzas:comisiones"))
        AdministradorExterno.obtener_o_crear("Gestora Andina")
        self.assertContains(self.client.get(reverse("propiedades:listado")), reverse("finanzas:comisiones"))
        self.client.force_login(self.duenio)
        self.assertNotContains(self.client.get(reverse("propiedades:listado")), reverse("finanzas:comisiones"))

    def test_contratos_del_propietario_solo_los_suyos(self):
        self.client.force_login(self.duenio)
        r = self.client.get(reverse("contratos_resumen"))
        self.assertContains(r, "Camila Valencia")
        self.assertNotContains(r, "Pedro Ajeno")
        self.client.force_login(self.admin)
        r = self.client.get(reverse("contratos_resumen"), {"buscar": "pedro"})
        self.assertContains(r, "Pedro Ajeno")
        self.assertNotContains(r, "Camila Valencia")

    def test_contratos_filtro_por_estado(self):
        crear_contrato(self.prop, self.admin, inicio=date(2030, 1, 1), nombre="Futuro Inquilino")
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("contratos_resumen")), "Futuro Inquilino")
        self.assertContains(self.client.get(reverse("contratos_resumen"), {"estado": "programados"}), "Futuro Inquilino")

    def test_inventario_resumen(self):
        Bien.objects.create(inventario=self.prop.inventario, nombre="Cama", cantidad=2,
                            estado_conservacion=EstadoConservacion.values[0], valor_unitario=150)
        self.client.force_login(self.duenio)
        r = self.client.get(reverse("inventario_resumen"))
        filas = list(r.context["pagina"])
        self.assertEqual([p.pk for p in filas], [self.prop.pk])
        self.assertEqual((filas[0].num_bienes, filas[0].valor_bienes), (2, 300))
        self.assertContains(r, reverse("incidencias:listado", args=[self.prop.codigo]))

    def test_contador_no_entra(self):
        self.client.force_login(crear_usuario(Rol.CONTADOR))
        self.assertEqual(self.client.get(reverse("contratos_resumen")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventario_resumen")).status_code, 403)
