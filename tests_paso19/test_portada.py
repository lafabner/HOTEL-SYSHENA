from django.test import TestCase
from django.contrib.staticfiles import finders
from alojamientos.models import Alojamiento, Municipio, FotoAlojamiento
from habitaciones.models import TipoHabitacion, Habitacion
from servicios.models import Servicio


class PortadaTests(TestCase):
    def crear_hotel(self):
        municipio = Municipio.objects.create(nombre='Municipio de prueba')
        return Alojamiento.objects.create(nombre='Nombre configurado', municipio=municipio,
            descripcion='Descripción guardada por administración',
            direccion='Dirección de prueba', telefono='3001234567', correo='hotel@example.test')

    def test_portada_sin_datos(self):
        respuesta = self.client.get('/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'hotel-cinema')
        self.assertEqual(len(respuesta.context['hero_media']), 4)

    def test_secciones_y_contenido_configurado(self):
        self.crear_hotel()
        respuesta = self.client.get('/')
        for texto in ('id="nosotros"', 'id="preguntas"', 'id="tu-visita"',
                      'Descripción guardada por administración', 'Nombre configurado',
                      'bienvenida.mp4', 'No es una grabación real', 'data-cinema-action="pause"'):
            self.assertContains(respuesta, texto)

    def test_textos_ampliados_sin_modificar_base(self):
        hotel = self.crear_hotel()
        tipo = TipoHabitacion.objects.create(alojamiento=hotel, nombre='Doble', descripcion='Texto de habitación')
        Habitacion.objects.create(alojamiento=hotel, tipo_habitacion=tipo, numero='101', capacidad=2, precio_noche=100000)
        servicio = Servicio.objects.create(alojamiento=hotel, nombre='Desayuno', descripcion='Texto de servicio', precio=15000)
        respuesta = self.client.get('/')
        self.assertContains(respuesta, 'Texto de habitación')
        self.assertContains(respuesta, 'Una opción para compartir')
        self.assertContains(respuesta, 'Texto de servicio')
        self.assertContains(respuesta, 'necesidades alimentarias')
        tipo.refresh_from_db()
        servicio.refresh_from_db()
        self.assertEqual(tipo.descripcion, 'Texto de habitación')
        self.assertEqual(servicio.descripcion, 'Texto de servicio')

    def test_fotografia_subida_antes_de_ilustraciones(self):
        hotel = self.crear_hotel()
        FotoAlojamiento.objects.create(alojamiento=hotel, imagen='alojamientos/real.jpg',
                                      texto_alternativo='Imagen suministrada', principal=True)
        respuesta = self.client.get('/')
        self.assertEqual(respuesta.context['hero_media'][0]['tipo'], 'imagen_real')
        self.assertEqual(len(respuesta.context['hero_media']), 5)

    def test_archivos_necesarios_existen(self):
        for archivo in ('css/portada.css', 'js/publico.js', 'video/bienvenida.mp4',
                        'img/alojamiento.jpg', 'img/habitacion-doble.jpg',
                        'img/habitacion-familiar.jpg', 'img/sitios/paisaje-guajira.jpg'):
            self.assertIsNotNone(finders.find(archivo), archivo)
