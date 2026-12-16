"""«Agregar bien»: nueva zona desde el formulario, sugerencias de nombres y fotografía del bien."""
import io
from decimal import Decimal

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from comun.pruebas import PruebaBase, crear_propiedad, crear_usuario
from inventario.models import Bien, Zona
from usuarios.models import Rol

BIEN = {"nombre": "Silla", "zona": "", "cantidad": "4", "estado_conservacion": "bueno", "valor_unitario": "25"}


def imagen(nombre="foto.png", formato="PNG", tamanio=(2400, 1200), modo="RGBA"):
    salida = io.BytesIO()
    Image.new(modo, tamanio, (120, 40, 160, 255) if modo == "RGBA" else (120, 40, 160)).save(salida, formato)
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type=f"image/{formato.lower()}")


class MejorasBienTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.inv = self.prop.inventario
        self.client.force_login(self.duenio)

    def u(self, nombre, *args):
        return reverse(f"inventario:{nombre}", args=[self.prop.codigo, *args])

    # Nueva zona ----------------------------------------------------------------------

    def test_nueva_zona_desde_el_formulario_del_bien(self):
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "zona_nueva": "  Dormitorio  principal "}, follow=True)
        bien = Bien.objects.get()
        self.assertEqual(bien.zona.nombre, "Dormitorio principal")
        self.assertContains(r, "Quedó en la zona «Dormitorio principal».")

    def test_nueva_zona_con_nombre_existente_se_reutiliza(self):
        sala = Zona.objects.create(inventario=self.inv, nombre="Sala")
        self.client.post(self.u("nuevo_bien"), {**BIEN, "zona_nueva": "SALA"})
        self.assertEqual(Bien.objects.get().zona, sala)
        self.assertEqual(Zona.objects.count(), 1)

    def test_zona_nueva_no_se_crea_si_el_bien_es_invalido(self):
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "cantidad": "0", "zona_nueva": "Patio"})
        self.assertContains(r, 'value="Patio"')  # se conserva lo escrito
        self.assertFalse(Zona.objects.exists())

    # Sugerencias de nombres ----------------------------------------------------------

    def test_lista_de_sugerencias_incluye_comunes_y_usados(self):
        Bien.objects.create(inventario=self.inv, nombre="Hamaca", cantidad=1, estado_conservacion="bueno", valor_unitario=1)
        r = self.client.get(self.u("ver") + "?nuevo=bien")
        sugerencias = r.context["sugerencias_bienes"]
        for nombre in ("Silla", "Mesa", "Sofá", "Cama", "Refrigeradora", "Televisor", "Hamaca"):
            self.assertIn(nombre, sugerencias)
        self.assertGreaterEqual(len(sugerencias), 30)
        self.assertContains(r, '<option value="Silla">')
        self.assertContains(r, 'list="lista-bienes"')


class FotografiaBienTests(PruebaBase):
    def setUp(self):
        super().setUp()
        self.prop = crear_propiedad(self.admin, self.duenio)
        self.inv = self.prop.inventario
        self.client.force_login(self.duenio)

    def u(self, nombre, *args):
        return reverse(f"inventario:{nombre}", args=[self.prop.codigo, *args])

    def test_foto_se_reduce_y_se_guarda_como_jpeg(self):
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": imagen()})
        bien = Bien.objects.get()
        self.assertTrue(bien.fotografia.name.endswith(".jpg"))
        with Image.open(bien.fotografia.path) as foto:
            self.assertEqual((foto.format, foto.size), ("JPEG", (1600, 800)))
        r = self.client.get(self.u("fotografia_bien", bien.pk))
        self.assertEqual(r["Content-Type"], "image/jpeg")
        pagina = self.client.get(self.u("ver"))
        self.assertContains(pagina, f'data-foto-url="{self.u("fotografia_bien", bien.pk)}"')  # icono que abre el visor
        self.assertNotContains(pagina, f'<img src="{self.u("fotografia_bien", bien.pk)}"')  # la tabla no carga la foto
        self.assertContains(pagina, 'id="visor-foto-bien"')

    def test_validaciones_de_la_foto(self):
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": SimpleUploadedFile("foto.pdf", b"%PDF-1.4")})
        self.assertContains(r, "La fotografía debe ser JPG, PNG o WebP.")
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": SimpleUploadedFile("foto.jpg", b"no es imagen")})
        self.assertContains(r, "El archivo no es una imagen válida.")
        grande = SimpleUploadedFile("foto.jpg", b"0" * (5 * 1024 * 1024 + 1))
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": grande})
        self.assertContains(r, "supera el tamaño máximo permitido de 5 MB")
        self.assertFalse(Bien.objects.exists())

    def test_foto_se_conserva_al_corregir_otro_campo(self):
        r = self.client.post(self.u("nuevo_bien"), {**BIEN, "cantidad": "0", "fotografia_archivo": imagen("sala.png")})
        self.assertContains(r, "sala.jpg (lista para guardar)")
        token = r.context["adjunto_foto"]["token"]
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_token": token})
        self.assertTrue(Bien.objects.get().fotografia)

    def test_reemplazar_y_quitar_borra_el_archivo_anterior(self):
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": imagen()})
        bien = Bien.objects.get()
        primera = bien.fotografia.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.u("editar_bien", bien.pk), {**BIEN, "fotografia_archivo": imagen("otra.jpg", "JPEG", modo="RGB")})
        bien.refresh_from_db()
        self.assertNotEqual(bien.fotografia.name, primera)
        self.assertFalse(default_storage.exists(primera))
        segunda = bien.fotografia.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.u("editar_bien", bien.pk), {**BIEN, "quitar_fotografia": "on"})
        bien.refresh_from_db()
        self.assertFalse(bien.fotografia)
        self.assertFalse(default_storage.exists(segunda))

    def test_editar_sin_tocar_la_foto_la_conserva(self):
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": imagen()})
        bien = Bien.objects.get()
        nombre = bien.fotografia.name
        self.client.post(self.u("editar_bien", bien.pk), {**BIEN, "cantidad": "6"})
        bien.refresh_from_db()
        self.assertEqual((bien.cantidad, bien.fotografia.name), (6, nombre))

    def test_retirar_bien_sin_incidencias_borra_la_foto(self):
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": imagen()})
        nombre = Bien.objects.get().fotografia.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.u("retirar_bien", Bien.objects.get().pk))
        self.assertFalse(default_storage.exists(nombre))

    def test_solo_quien_consulta_la_propiedad_ve_la_foto(self):
        self.client.post(self.u("nuevo_bien"), {**BIEN, "fotografia_archivo": imagen()})
        url = self.u("fotografia_bien", Bien.objects.get().pk)
        self.client.force_login(crear_usuario(Rol.PROPIETARIO))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
