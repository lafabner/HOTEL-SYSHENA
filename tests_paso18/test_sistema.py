import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from alojamientos.models import Alojamiento, FotoAlojamiento, Municipio, SitioTuristico
from core.errores import ErrorNegocio
from core.templatetags.imagenes import foto_habitacion, foto_sitio, moneda_cop
from habitaciones.models import Habitacion, TipoHabitacion
from huespedes.models import Huesped
from operaciones.logica import realizar_checkin, realizar_checkout
from pagos.logica import registrar_pago
from reservas.logica import crear_reserva
from reservas.models import Reserva
from usuarios.models import Rol, Usuario


class SistemaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.roles = {r: Rol.objects.create(nombre=r) for r in
                     ('ADMINISTRADOR', 'RECEPCIONISTA', 'CLIENTE', 'GERENTE')}
        cls.admin = Usuario.objects.create_superuser('administrador', 'admin@example.test', 'ClaveLocal!2026')
        cls.cliente = Usuario.objects.create_user('visitante', 'visitante@example.test', 'ClaveLocal!2026')
        cls.recepcion = Usuario.objects.create_user('recep', 'recep@example.test', 'ClaveLocal!2026',
                                                   rol=cls.roles['RECEPCIONISTA'])
        cls.gerente = Usuario.objects.create_user('geren', 'geren@example.test', 'ClaveLocal!2026',
                                                 rol=cls.roles['GERENTE'])
        municipio = Municipio.objects.create(nombre='Riohacha')
        cls.hotel = Alojamiento.objects.create(
            nombre='Posada Guajira Serena', municipio=municipio, descripcion='Hospedaje de prueba',
            direccion='Calle de prueba', telefono='3001234567', correo='hotel@example.test')
        cls.tipo = TipoHabitacion.objects.create(alojamiento=cls.hotel, nombre='Doble')
        cls.habitacion = Habitacion.objects.create(alojamiento=cls.hotel, tipo_habitacion=cls.tipo,
                                                   numero='101', capacidad=2, precio_noche=140000)
        cls.huesped = Huesped.objects.create(usuario=cls.cliente, nombres='Ana', apellidos='Prueba',
                                            tipo_documento='CC', numero_documento='12345678',
                                            telefono='3001234567', correo=cls.cliente.email)
        cls.sitio = SitioTuristico.objects.create(alojamiento=cls.hotel, nombre='Destino de prueba',
                                                  descripcion='Descripción registrada', distancia_km=10)

    def datos_registro(self, **cambios):
        datos = {'nombres': 'Luisa', 'apellidos': 'Prueba', 'tipo_documento': 'CC',
                 'numero_documento': '87654321', 'telefono': '3007654321',
                 'correo': 'nueva@example.test', 'password': 'ClaveNueva!2026',
                 'confirmar_password': 'ClaveNueva!2026'}
        datos.update(cambios)
        return datos

    def nueva_reserva(self):
        hoy = timezone.localdate()
        return crear_reserva(huesped=self.huesped, habitacion=self.habitacion,
                             fecha_entrada=hoy, fecha_salida=hoy + timedelta(days=2),
                             numero_huespedes=2, creada_por=self.admin)

    def test_portada_anonima_con_galeria_y_favicon(self):
        respuesta = self.client.get('/')
        for texto in ('Haz una pausa.', 'Destino de prueba', 'favicon.svg', 'habitacion-doble.jpg',
                      'paisaje-guajira.jpg', 'public-entrada'):
            self.assertContains(respuesta, texto)
        self.assertNotContains(respuesta, 'atención al huésped')
        self.assertNotContains(respuesta, 'Respuesta en menos de 24')

    def test_portada_accesible_con_sesion(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get('/'), 'Haz una pausa.')

    def test_foto_real_prioritaria(self):
        FotoAlojamiento.objects.create(alojamiento=self.hotel, imagen='alojamientos/real.jpg',
                                        texto_alternativo='Fachada real', principal=True)
        self.assertContains(self.client.get('/'), '/media/alojamientos/real.jpg')

    def test_portada_sin_sitios_tiene_estado_vacio(self):
        SitioTuristico.objects.all().delete()
        self.assertContains(self.client.get('/'), 'aún no ha registrado sitios turísticos')

    def test_resolver_imagenes(self):
        self.assertIn('familiar.jpg', foto_habitacion('Familiar superior'))
        self.assertIn('doble.jpg', foto_habitacion('Doble'))
        self.assertIn('sencilla.jpg', foto_habitacion('Estándar'))
        self.assertIn('paisaje-guajira.jpg', foto_sitio('Sitio sin fotografía'))
        self.assertEqual(moneda_cop(140000), '$140.000')

    def test_registro_crea_cliente_y_huesped(self):
        self.assertRedirects(self.client.post('/registro/', self.datos_registro()), '/mis-reservas/')
        usuario = Usuario.objects.get(email='nueva@example.test')
        self.assertEqual(usuario.rol.nombre, 'CLIENTE')
        self.assertEqual(usuario.huesped.numero_documento, '87654321')

    def test_registro_es_atomico(self):
        with patch('huespedes.models.Huesped.objects.create', side_effect=RuntimeError('prueba')):
            with self.assertRaises(RuntimeError):
                self.client.post('/registro/', self.datos_registro())
        self.assertFalse(Usuario.objects.filter(email='nueva@example.test').exists())

    def test_registro_rechaza_documento_con_letras(self):
        respuesta = self.client.post('/registro/', self.datos_registro(numero_documento='123ABC'))
        self.assertContains(respuesta, 'solo acepta números')
        self.assertFalse(Usuario.objects.filter(email='nueva@example.test').exists())

    def test_registro_rechaza_telefono_invalido(self):
        self.assertContains(self.client.post('/registro/', self.datos_registro(telefono='300-ABC')),
                            'solo acepta números')

    def test_registro_rechaza_correo_duplicado(self):
        self.assertContains(self.client.post('/registro/', self.datos_registro(correo=self.cliente.email)),
                            'Ya existe una cuenta')

    def test_login_redirige_por_rol(self):
        for usuario, destino in [(self.admin, '/dashboard/'), (self.recepcion, '/reservas/'),
                                  (self.gerente, '/dashboard/'), (self.cliente, '/mis-reservas/')]:
            self.client.logout()
            respuesta = self.client.post('/login/', {'username': usuario.username, 'password': 'ClaveLocal!2026'})
            self.assertRedirects(respuesta, destino)

    def test_login_por_correo(self):
        respuesta = self.client.post('/login/', {'username': self.cliente.email, 'password': 'ClaveLocal!2026'})
        self.assertRedirects(respuesta, '/mis-reservas/')

    def test_cliente_no_ve_administracion(self):
        self.client.force_login(self.cliente)
        for ruta in ('usuarios', 'configuracion', 'reservas', 'operacion', 'pagos', 'reportes'):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 403)

    def test_pantallas_admin_cargan(self):
        self.client.force_login(self.admin)
        for ruta in ('dashboard', 'habitaciones', 'reservas', 'operacion', 'pagos', 'reportes',
                     'usuarios', 'configuracion', 'huespedes', 'disponibilidad'):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 200, ruta)

    def test_imagenes_en_habitaciones_y_disponibilidad(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get('/habitaciones/'), 'habitacion-doble.jpg')
        hoy = timezone.localdate()
        respuesta = self.client.get('/disponibilidad/', {
            'fecha_entrada': hoy.isoformat(), 'fecha_salida': (hoy+timedelta(days=2)).isoformat(),
            'huespedes': 2})
        self.assertContains(respuesta, 'habitacion-doble.jpg')
        self.assertContains(respuesta, 'data-habitacion')

    def test_cliente_crea_reserva_y_vuelve_a_su_lista(self):
        self.client.force_login(self.cliente)
        hoy = timezone.localdate()
        respuesta = self.client.post('/reservas/nueva/', {
            'fecha_entrada': hoy.isoformat(), 'fecha_salida': (hoy+timedelta(days=2)).isoformat(),
            'numero_huespedes': 2, 'habitacion': self.habitacion.pk, 'observaciones': ''})
        self.assertRedirects(respuesta, '/mis-reservas/')
        self.assertEqual(Reserva.objects.get().huesped, self.huesped)

    def test_no_hay_doble_reserva(self):
        self.nueva_reserva()
        with self.assertRaises(ErrorNegocio):
            self.nueva_reserva()

    def test_checkin_pago_checkout(self):
        reserva = self.nueva_reserva()
        realizar_checkin(reserva, self.admin)
        with self.assertRaises(ErrorNegocio):
            realizar_checkout(reserva, self.admin)
        reserva.refresh_from_db()
        registrar_pago(reserva, reserva.saldo_pendiente, 'EFECTIVO', self.admin)
        realizar_checkout(reserva, self.admin)
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, Reserva.FINALIZADA)

    def test_pago_excesivo_bloqueado(self):
        reserva = self.nueva_reserva()
        with self.assertRaises(ErrorNegocio):
            registrar_pago(reserva, 99999999, 'EFECTIVO', self.admin)

    def test_recuperacion_correo_desconocido_no_filtra_cuenta(self):
        respuesta = self.client.post(reverse('password_reset'), {'email': 'ausente@example.test'})
        self.assertRedirects(respuesta, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_recuperacion_completa_y_token_no_reutilizable(self):
        self.client.post(reverse('password_reset'), {'email': self.cliente.email})
        self.assertEqual(len(mail.outbox), 1)
        enlace = re.search(r'http://testserver(/[^\s]+)', mail.outbox[0].body).group(1)
        respuesta = self.client.get(enlace)
        interno = respuesta['Location']
        self.assertContains(self.client.get(interno), 'Elige tu nueva contraseña')
        self.assertRedirects(self.client.post(interno, {
            'new_password1': 'NuevaSegura!7283', 'new_password2': 'NuevaSegura!7283'}),
            reverse('password_reset_complete'))
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.check_password('NuevaSegura!7283'))
        self.assertContains(self.client.get(enlace, follow=True), 'ya no es válido')

    @override_settings(PASSWORD_RESET_TIMEOUT=0)
    def test_token_vencido(self):
        token = default_token_generator.make_token(self.cliente)
        with patch.object(default_token_generator, '_now',
                          return_value=timezone.now().replace(tzinfo=None)+timedelta(seconds=2)):
            enlace = reverse('password_reset_confirm', kwargs={
                'uidb64': urlsafe_base64_encode(force_bytes(self.cliente.pk)), 'token': token})
            self.assertContains(self.client.get(enlace), 'ya no es válido')
