"""Pruebas del listado de propiedades y la ficha (RF-09, RF-10)."""
from datetime import date
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from comun.pruebas import PruebaBase, cambiar_titular, crear_contrato, crear_propiedad, crear_usuario, momento
from contratos.models import Modalidad
from propiedades.models import EstadoPropiedad, TipoPropiedad
from usuarios.models import Rol

HOY = date(2026, 6, 15)


class ListadoPropiedadesTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.otro = crear_usuario(Rol.PROPIETARIO)
        self.otro.first_name, self.otro.last_name = "Lucía", "Paredes"
        self.otro.save()
        self.dep = crear_propiedad(self.admin, self.duenio)  # DEP, con contrato de renta fija
        self.casa = crear_propiedad(self.admin, self.otro, tipo=TipoPropiedad.CASA)  # libre
        self.local = crear_propiedad(self.admin, self.otro, tipo=TipoPropiedad.LOCAL_COMERCIAL)  # anticresis
        crear_contrato(self.dep, self.admin, inicio=date(2026, 2, 1))
        crear_contrato(
            self.local, self.admin, inicio=date(2026, 2, 1), fin=date(2027, 1, 31),
            modalidad=Modalidad.ANTICRESIS, monto_anticresis=10000, plazo_meses=12,
        )
        parche = mock.patch("propiedades.consultas.timezone.localdate", return_value=HOY)
        parche.start()
        self.addCleanup(parche.stop)

    def listar(self, usuario, **parametros):
        self.client.force_login(usuario)
        return self.client.get(reverse("propiedades:listado"), parametros)

    def codigos(self, respuesta):
        return [p.codigo for p in respuesta.context["pagina"]]

    def test_administrador_ve_todas_las_activas(self):
        baja = crear_propiedad(self.admin, self.otro)
        baja.estado, baja.fecha_baja, baja.baja_por = EstadoPropiedad.BAJA, timezone.now(), self.admin
        baja.save()
        r = self.listar(self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(self.codigos(r)), {self.dep.codigo, self.casa.codigo, self.local.codigo})
        self.assertContains(r, "Propiedades")
        self.assertContains(r, "Todos los propietarios")

    def test_propietario_solo_ve_las_de_su_titularidad_vigente(self):
        r = self.listar(self.duenio)
        self.assertEqual(self.codigos(r), [self.dep.codigo])
        self.assertContains(r, "Mis propiedades")
        self.assertNotContains(r, "Todos los propietarios")

    def test_titular_anterior_deja_de_ver_la_propiedad(self):
        cambiar_titular(self.dep, self.otro, self.admin, momento(2026, 5, 1))
        self.assertEqual(self.codigos(self.listar(self.duenio)), [])
        self.assertIn(self.dep.codigo, self.codigos(self.listar(self.otro)))

    def test_propietario_no_filtra_por_otros_propietarios(self):
        r = self.listar(self.duenio, propietario=self.otro.pk)
        self.assertEqual(self.codigos(r), [self.dep.codigo])

    def test_contador_no_tiene_acceso(self):
        self.assertEqual(self.listar(crear_usuario(Rol.CONTADOR)).status_code, 403)

    def test_sin_sesion_redirige_al_inicio_de_sesion(self):
        r = self.client.get(reverse("propiedades:listado"))
        self.assertRedirects(r, f"{reverse('usuarios:iniciar_sesion')}?next={reverse('propiedades:listado')}")

    def test_estado_es_la_modalidad_del_contrato_vigente_o_libre(self):
        r = self.listar(self.admin)
        estados = {p.codigo: p.ocupacion for p in r.context["pagina"]}
        self.assertEqual(estados[self.dep.codigo], Modalidad.RENTA_FIJA)
        self.assertEqual(estados[self.casa.codigo], "libre")
        self.assertEqual(estados[self.local.codigo], Modalidad.ANTICRESIS)

    def test_contrato_futuro_o_vencido_cuenta_como_libre(self):
        crear_contrato(self.casa, self.admin, inicio=date(2026, 9, 1), nombre="Ana")
        self.assertEqual(self.codigos(self.listar(self.admin, estado="libre")), [self.casa.codigo])

    def test_filtros_por_estado_tipo_y_propietario(self):
        self.assertEqual(self.codigos(self.listar(self.admin, estado="anticresis")), [self.local.codigo])
        self.assertEqual(self.codigos(self.listar(self.admin, tipo="casa")), [self.casa.codigo])
        self.assertEqual(
            set(self.codigos(self.listar(self.admin, propietario=self.otro.pk))), {self.casa.codigo, self.local.codigo}
        )

    def test_busqueda_por_codigo_y_propietario_sin_tildes(self):
        self.assertEqual(self.codigos(self.listar(self.admin, buscar=self.casa.codigo.lower())), [self.casa.codigo])
        self.assertEqual(
            set(self.codigos(self.listar(self.admin, buscar="lucia paredes"))), {self.casa.codigo, self.local.codigo}
        )

    def test_valores_invalidos_se_ignoran(self):
        r = self.listar(self.admin, tipo="castillo", estado="en_reparacion", vista="lista", propietario="x")
        self.assertEqual(len(self.codigos(r)), 3)
        self.assertEqual(r.context["vista"], "tabla")

    def test_vista_de_tarjetas(self):
        r = self.listar(self.admin, vista="tarjetas")
        self.assertContains(r, "<article class=\"tarjeta-propiedad", count=3)
        self.assertTemplateUsed(r, "propiedades/listado.html")

    def test_inicio_lleva_al_listado(self):
        self.client.force_login(self.duenio)
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("propiedades:listado"))


class FichaPropiedadTests(PruebaBase):
    def test_ficha_visible_solo_para_quien_puede_listarla(self):
        otro = crear_usuario(Rol.PROPIETARIO)
        dep = crear_propiedad(self.admin, self.duenio)
        url = reverse("propiedades:ficha", args=[dep.codigo])
        self.client.force_login(self.admin)
        r = self.client.get(url)
        self.assertContains(r, dep.codigo)
        self.assertContains(r, "Titular vigente")
        self.client.force_login(self.duenio)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(otro)
        self.assertEqual(self.client.get(url).status_code, 404)
