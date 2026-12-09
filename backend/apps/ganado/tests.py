import io
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.models import User

from .models import AlertaSpot, AsignacionSpot, Corraleta, FotoRecorrido, ParadaRecorrido, PosicionSpot, RecorridoGanado
from .tasks import consultar_spot, verificar_sin_senal

TOTAL_CORRALETAS = 27


def token(user):
    return str(RefreshToken.for_user(user).access_token)


def crear_usuario(username, rol):
    return User.objects.create_user(username=username, password='rsm12345', rol=rol)


def crear_corraleta(nombre, lat=29.5, lng=-101.5):
    return Corraleta.objects.create(nombre=nombre, lat=lat, lng=lng)


def crear_recorrido(responsable, corraleta1=None, corraleta2=None):
    c1 = corraleta1 or crear_corraleta('C-A')
    c2 = corraleta2 or crear_corraleta('C-B', lat=29.6)
    r = RecorridoGanado.objects.create(
        fecha='2026-06-26',
        responsable=responsable,
        estado_hato='bien',
        color='azul_claro',
        narrativa='Recorrido de prueba',
        created_by=responsable,
    )
    ParadaRecorrido.objects.create(recorrido=r, corraleta=c1, orden=1)
    ParadaRecorrido.objects.create(recorrido=r, corraleta=c2, orden=2)
    return r


class CorraletasPrecargadasTest(TestCase):
    def test_corraletas_precargadas_existen(self):
        self.assertEqual(Corraleta.objects.count(), TOTAL_CORRALETAS)


class RecorridoModelTest(TestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_test', 'campo')
        self.c1 = crear_corraleta('X1')
        self.c2 = crear_corraleta('X2', lat=29.6)

    def test_crear_recorrido_con_paradas_ordenadas(self):
        r = RecorridoGanado.objects.create(
            fecha='2026-06-26',
            responsable=self.campo,
            estado_hato='bien',
            color='verde',
            narrativa='Test orden',
            created_by=self.campo,
        )
        ParadaRecorrido.objects.create(recorrido=r, corraleta=self.c1, orden=1)
        ParadaRecorrido.objects.create(recorrido=r, corraleta=self.c2, orden=2)
        paradas = list(r.paradas.all())
        self.assertEqual(len(paradas), 2)
        self.assertEqual(paradas[0].orden, 1)
        self.assertEqual(paradas[1].orden, 2)


class RecorridoAPITest(APITestCase):
    def setUp(self):
        self.campo1 = crear_usuario('campo_uno', 'campo')
        self.campo2 = crear_usuario('campo_dos', 'campo')
        self.admin = crear_usuario('admin_test', 'administrador')
        self.c1 = crear_corraleta('API-C1')
        self.c2 = crear_corraleta('API-C2', lat=29.6)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_campo_solo_ve_sus_recorridos(self):
        r1 = crear_recorrido(self.campo1, self.c1, self.c2)
        crear_recorrido(self.campo2, self.c1, self.c2)
        self._auth(self.campo1)
        resp = self.client.get('/api/v1/ganado/recorridos/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids = [r['id'] for r in resp.data]
        self.assertIn(r1.id, ids)
        self.assertEqual(len(ids), 1)

    def test_administrador_ve_todos(self):
        crear_recorrido(self.campo1, self.c1, self.c2)
        crear_recorrido(self.campo2, self.c1, self.c2)
        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/recorridos/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 2)

    def test_crear_recorrido_requiere_2_paradas(self):
        self._auth(self.campo1)
        data = {
            'fecha': '2026-06-26',
            'responsable': self.campo1.id,
            'estado_hato': 'bien',
            'color': 'azul_claro',
            'narrativa': 'Test',
            'paradas': [{'corraleta': self.c1.id, 'orden': 1}],
        }
        resp = self.client.post('/api/v1/ganado/recorridos/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_crear_recorrido_exitoso(self):
        self._auth(self.campo1)
        data = {
            'fecha': '2026-06-26',
            'responsable': self.campo1.id,
            'estado_hato': 'bien',
            'color': 'verde',
            'narrativa': 'Salieron de los corrales nuevos',
            'paradas': [
                {'corraleta': self.c1.id, 'orden': 1},
                {'corraleta': self.c2.id, 'orden': 2},
            ],
        }
        resp = self.client.post('/api/v1/ganado/recorridos/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_crear_recorrido_sin_responsable_usa_usuario_actual(self):
        """Caso real: frontend no envía responsable porque user.id no está en el perfil localStorage."""
        self._auth(self.campo1)
        data = {
            'fecha': '2026-06-26',
            # sin 'responsable' — simula el bug del frontend
            'estado_hato': 'bien',
            'color': 'azul_claro',
            'narrativa': 'Test sin responsable explícito',
            'paradas': [
                {'corraleta': self.c1.id, 'orden': 1},
                {'corraleta': self.c2.id, 'orden': 2},
            ],
        }
        resp = self.client.post('/api/v1/ganado/recorridos/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        recorrido = RecorridoGanado.objects.get(pk=resp.data['id'])
        self.assertEqual(recorrido.responsable, self.campo1)

    def test_maximo_4_fotos(self):
        from PIL import Image

        r = crear_recorrido(self.campo1, self.c1, self.c2)
        self._auth(self.campo1)
        url = f'/api/v1/ganado/recorridos/{r.id}/fotos/'

        def make_img():
            img = Image.new('RGB', (10, 10), color='green')
            buf = io.BytesIO()
            img.save(buf, format='JPEG')
            buf.seek(0)
            buf.name = 'test.jpg'
            return buf

        for _ in range(4):
            resp = self.client.post(url, {'foto': make_img()}, format='multipart')
            self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        resp = self.client.post(url, {'foto': make_img()}, format='multipart')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_asistente_ve_recorrido(self):
        r = crear_recorrido(self.campo1, self.c1, self.c2)
        r.asistentes.add(self.campo2)
        self._auth(self.campo2)
        resp = self.client.get('/api/v1/ganado/recorridos/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids = [item['id'] for item in resp.data]
        self.assertIn(r.id, ids)


class IniciarFinalizarAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('campo_flow', 'campo')
        self.c1 = crear_corraleta('Flow-C1')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_en_curso(self):
        return RecorridoGanado.objects.create(
            fecha='2026-06-27',
            responsable=self.campo,
            created_by=self.campo,
            color='verde',
        )

    def test_iniciar_recorrido_crea_en_curso(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/ganado/recorridos/iniciar/',
            {'fecha': '2026-06-27', 'color': 'verde'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['estado'], 'en_curso')

    def test_agregar_parada_con_corraleta(self):
        self._auth(self.campo)
        rec = self._crear_en_curso()
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/agregar-parada/',
            {'corraleta': self.c1.id},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['orden'], 1)

    def test_agregar_parada_con_nombre_libre(self):
        self._auth(self.campo)
        rec = self._crear_en_curso()
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/agregar-parada/',
            {'nombre_libre': 'La lomita del aguaje', 'lat': '29.520', 'lng': '-101.555'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['nombre_libre'], 'La lomita del aguaje')

    def test_parada_sin_corraleta_ni_nombre_libre_falla(self):
        self._auth(self.campo)
        rec = self._crear_en_curso()
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/agregar-parada/',
            {},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_finalizar_cambia_estado_y_hora_fin(self):
        self._auth(self.campo)
        rec = self._crear_en_curso()
        resp = self.client.patch(
            f'/api/v1/ganado/recorridos/{rec.id}/finalizar/',
            {'estado_hato': 'bien', 'narrativa': 'Todo bien en el rancho.'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rec.refresh_from_db()
        self.assertEqual(rec.estado, RecorridoGanado.Estado.FINALIZADO)
        self.assertIsNotNone(rec.hora_fin)


class SyncParadasAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('sync_campo', 'campo')
        self.otro_campo = crear_usuario('sync_otro', 'campo')
        self.admin = crear_usuario('sync_admin', 'administrador')
        self.c1 = crear_corraleta('Sync-C1')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_en_curso(self, responsable=None):
        return RecorridoGanado.objects.create(
            fecha='2026-06-27',
            responsable=responsable or self.campo,
            created_by=responsable or self.campo,
            color='verde',
        )

    def test_sync_paradas_reemplaza_existentes(self):
        rec = self._crear_en_curso()
        ParadaRecorrido.objects.create(recorrido=rec, nombre_libre='Vieja', orden=1)
        self._auth(self.campo)
        body = {
            'paradas': [
                {'orden': 1, 'corraleta_id': self.c1.id, 'timestamp': '2026-06-27T09:15:00Z'},
                {
                    'orden': 2,
                    'nombre_libre': 'Orilla de la cerca del 3A',
                    'lat': '29.521', 'lng': '-101.566',
                    'timestamp': '2026-06-27T11:30:00Z',
                },
            ],
        }
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/sync-paradas/', body, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rec.refresh_from_db()
        paradas = list(rec.paradas.all())
        self.assertEqual(len(paradas), 2)
        self.assertEqual(paradas[0].corraleta_id, self.c1.id)
        self.assertEqual(paradas[1].nombre_libre, 'Orilla de la cerca del 3A')
        self.assertIsNotNone(paradas[0].hora_llegada)

    def test_sync_solo_responsable_o_admin(self):
        rec = self._crear_en_curso()
        body = {'paradas': [{'orden': 1, 'corraleta_id': self.c1.id, 'timestamp': '2026-06-27T09:15:00Z'}]}

        self._auth(self.otro_campo)
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/sync-paradas/', body, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.admin)
        resp = self.client.post(
            f'/api/v1/ganado/recorridos/{rec.id}/sync-paradas/', body, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class HeatmapPastoreoAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('heat_campo', 'campo')
        self.admin = crear_usuario('heat_admin', 'administrador')
        self.c1 = crear_corraleta('Heat-C1', lat=29.5, lng=-101.5)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_finalizado(self, fecha):
        rec = RecorridoGanado.objects.create(
            fecha=fecha,
            responsable=self.campo,
            created_by=self.campo,
            estado=RecorridoGanado.Estado.FINALIZADO,
            estado_hato='bien',
            narrativa='ok',
            color='verde',
        )
        ParadaRecorrido.objects.create(recorrido=rec, corraleta=self.c1, orden=1)
        ParadaRecorrido.objects.create(recorrido=rec, nombre_libre='Libre', lat='29.510', lng='-101.510', orden=2)
        return rec

    def test_heatmap_retorna_coordenadas_con_peso(self):
        self._crear_finalizado('2026-06-20')
        self._crear_finalizado('2026-06-21')
        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/heatmap/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        total_peso = sum(p['weight'] for p in resp.data)
        self.assertEqual(total_peso, 4)
        corraleta_bucket = next(p for p in resp.data if p['weight'] >= 2)
        self.assertEqual(corraleta_bucket['weight'], 2)

    def test_heatmap_filtra_por_fecha(self):
        self._crear_finalizado('2026-06-01')
        self._crear_finalizado('2026-06-25')
        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/heatmap/', {'fecha_desde': '2026-06-20'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        total_peso = sum(p['weight'] for p in resp.data)
        self.assertEqual(total_peso, 2)

    def test_heatmap_requiere_admin(self):
        self._crear_finalizado('2026-06-20')
        self._auth(self.campo)
        resp = self.client.get('/api/v1/ganado/heatmap/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_heatmap_no_infla_peso_por_paradas_vecinas_del_mismo_recorrido(self):
        """Una ruta nueva con varias paradas cercanas en una sola salida cuenta como 1 visita por celda."""
        c2 = crear_corraleta('Heat-C2', lat=29.7, lng=-101.7)
        c3 = crear_corraleta('Heat-C3', lat=29.7001, lng=-101.7001)
        rec = RecorridoGanado.objects.create(
            fecha='2026-06-22',
            responsable=self.campo,
            created_by=self.campo,
            estado=RecorridoGanado.Estado.FINALIZADO,
            estado_hato='bien',
            narrativa='primera vez en esta ruta',
            color='verde',
        )
        ParadaRecorrido.objects.create(recorrido=rec, corraleta=c2, orden=1)
        ParadaRecorrido.objects.create(recorrido=rec, corraleta=c3, orden=2)
        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/heatmap/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        bucket_nuevo = next(p for p in resp.data if round(p['lat'], 3) == 29.7)
        self.assertEqual(bucket_nuevo['weight'], 1)




class ClasificacionCorraletasAPITest(APITestCase):
    def setUp(self):
        self.admin = crear_usuario('clasif_admin', 'administrador')
        self.campo = crear_usuario('clasif_campo', 'campo')
        # Corraletas con 1, 2, 3 y 10 visitas respectivamente + una sin uso.
        self.baja = crear_corraleta('Clasif-Baja', lat=29.1)
        self.media_1 = crear_corraleta('Clasif-Media1', lat=29.2)
        self.media_2 = crear_corraleta('Clasif-Media2', lat=29.3)
        self.alta = crear_corraleta('Clasif-Alta', lat=29.4)
        self.sin_uso = crear_corraleta('Clasif-SinUso', lat=29.9)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _visitar(self, corraleta, veces):
        for i in range(veces):
            rec = RecorridoGanado.objects.create(
                fecha='2026-06-15',
                responsable=self.campo,
                created_by=self.campo,
                estado=RecorridoGanado.Estado.FINALIZADO,
                estado_hato='bien',
                narrativa='visita',
                color='verde',
            )
            ParadaRecorrido.objects.create(recorrido=rec, corraleta=corraleta, orden=1)

    def test_clasificacion_requiere_admin(self):
        self._auth(self.campo)
        resp = self.client.get('/api/v1/ganado/corraletas/clasificacion/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_clasificacion_percentiles_correctos(self):
        # visitas: baja=1, media_1=2, media_2=3, alta=10, sin_uso=0
        # sorted valores no-cero = [1, 2, 3, 10]
        # p25 (interp lineal) = 1.75 -> baja: visitas <= 1.75
        # p75 (interp lineal) = 4.75 -> alta: visitas >= 4.75
        self._visitar(self.baja, 1)
        self._visitar(self.media_1, 2)
        self._visitar(self.media_2, 3)
        self._visitar(self.alta, 10)

        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/corraletas/clasificacion/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        por_nombre = {c['nombre']: c for c in resp.data}
        self.assertEqual(por_nombre['Clasif-Baja']['clase'], 'baja')
        self.assertEqual(por_nombre['Clasif-Media1']['clase'], 'media')
        self.assertEqual(por_nombre['Clasif-Media2']['clase'], 'media')
        self.assertEqual(por_nombre['Clasif-Alta']['clase'], 'alta')
        self.assertEqual(por_nombre['Clasif-SinUso']['clase'], 'sin_uso')
        self.assertEqual(por_nombre['Clasif-SinUso']['visitas'], 0)
        self.assertEqual(por_nombre['Clasif-Alta']['visitas'], 10)

    def test_clasificacion_filtra_por_fecha(self):
        self._visitar(self.alta, 5)
        RecorridoGanado.objects.filter(fecha='2026-06-15').update(fecha='2026-01-01')
        self._auth(self.admin)
        resp = self.client.get(
            '/api/v1/ganado/corraletas/clasificacion/', {'fecha_desde': '2026-06-01'},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        por_nombre = {c['nombre']: c for c in resp.data}
        self.assertEqual(por_nombre['Clasif-Alta']['visitas'], 0)


def _mock_feed_response(messages):
    mock_resp = Mock()
    mock_resp.json.return_value = {
        'response': {
            'feedMessageResponse': {
                'messages': {'message': messages},
            },
        },
    }
    return mock_resp


class SpotAPITest(APITestCase):
    def setUp(self):
        self.admin = crear_usuario('spot_admin', 'administrador')
        self.campo = crear_usuario('spot_campo', 'campo')
        self.asignacion = AsignacionSpot.objects.create(asignado_por=self.admin)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    @patch('apps.ganado.tasks.requests.get')
    def test_posicion_duplicada_no_se_guarda(self, mock_get):
        mensaje = {
            'id': 111, 'latitude': 29.51, 'longitude': -101.55,
            'altitude': 500, 'dateTime': '2026-08-11T10:00:00+0000',
            'messageType': 'TRACK', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()
        consultar_spot()

        self.assertEqual(PosicionSpot.objects.filter(spot_message_id=111).count(), 1)

    @override_settings(SPOT_MODO_PRUEBAS=False)
    @patch('apps.ganado.tasks.requests.get')
    def test_alerta_fuera_perimetro_se_genera(self, mock_get):
        mensaje = {
            'id': 222, 'latitude': 29.40, 'longitude': -101.40,
            'altitude': 500, 'dateTime': '2026-08-11T10:05:00+0000',
            'messageType': 'TRACK', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()

        posicion = PosicionSpot.objects.get(spot_message_id=222)
        self.assertFalse(posicion.dentro_perimetro)
        self.assertTrue(
            AlertaSpot.objects.filter(tipo=AlertaSpot.Tipo.FUERA_PERIMETRO, posicion=posicion).exists()
        )

    @override_settings(SPOT_MODO_PRUEBAS=True)
    @patch('apps.ganado.tasks.requests.get')
    def test_modo_pruebas_no_genera_alerta_fuera_perimetro(self, mock_get):
        """En modo pruebas se valida contra el polígono de El Paso y nunca se alerta perímetro."""
        mensaje = {
            'id': 223, 'latitude': 29.40, 'longitude': -101.40,
            'altitude': 500, 'dateTime': '2026-08-11T10:06:00+0000',
            'messageType': 'TRACK', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()

        posicion = PosicionSpot.objects.get(spot_message_id=223)
        self.assertFalse(posicion.dentro_perimetro)
        self.assertFalse(
            AlertaSpot.objects.filter(tipo=AlertaSpot.Tipo.FUERA_PERIMETRO, posicion=posicion).exists()
        )

    def test_alerta_sin_senal_no_duplicada(self):
        PosicionSpot.objects.create(
            asignacion=self.asignacion,
            spot_message_id=333,
            lat=29.51,
            lng=-101.55,
            fecha_hora_spot=timezone.now() - timedelta(hours=3),
            message_type='TRACK',
            bateria='GOOD',
            dentro_perimetro=True,
        )

        verificar_sin_senal()
        verificar_sin_senal()

        self.assertEqual(
            AlertaSpot.objects.filter(tipo=AlertaSpot.Tipo.SIN_SENAL, resuelta=False).count(), 1,
        )

    @patch('apps.ganado.tasks.requests.get')
    def test_posicion_nueva_resuelve_alerta_sin_senal(self, mock_get):
        """Al volver la señal, la alerta SIN_SEÑAL abierta debe cerrarse sola."""
        vieja = PosicionSpot.objects.create(
            asignacion=self.asignacion,
            spot_message_id=444,
            lat=29.51,
            lng=-101.55,
            fecha_hora_spot=timezone.now() - timedelta(hours=5),
            message_type='STOP',
            bateria='GOOD',
            dentro_perimetro=True,
        )
        AlertaSpot.objects.create(
            asignacion=self.asignacion, tipo=AlertaSpot.Tipo.SIN_SENAL,
            mensaje='sin señal', posicion=vieja,
        )

        mensaje = {
            'id': 445, 'latitude': 29.51, 'longitude': -101.55,
            'altitude': 500, 'dateTime': timezone.now().isoformat(),
            'messageType': 'STOP', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()

        self.assertEqual(
            AlertaSpot.objects.filter(tipo=AlertaSpot.Tipo.SIN_SENAL, resuelta=False).count(), 0,
        )

    def test_campo_ve_estado_pero_no_historial_ni_posiciones_ni_alertas(self):
        """Campo consulta /spot/estado/ para saber si mostrar iniciar/terminar, pero no ve
        el historial de asignaciones, las posiciones crudas ni las alertas."""
        self._auth(self.campo)
        resp = self.client.get('/api/v1/ganado/spot/estado/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        resp = self.client.get('/api/v1/ganado/spot/asignaciones/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        resp = self.client.get('/api/v1/ganado/spot/posiciones/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        resp = self.client.get('/api/v1/ganado/spot/alertas/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/spot/estado/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_campo_puede_iniciar_y_terminar_su_recorrido(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/ganado/spot/asignaciones/', {'nombre': 'Recorrido potrero norte'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        nueva_id = resp.data['id']

        resp = self.client.patch(f'/api/v1/ganado/spot/asignaciones/{nueva_id}/desactivar/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    @patch('apps.ganado.tasks.requests.get')
    def test_mensaje_tardio_se_vincula_al_recorrido_recien_cerrado(self, mock_get):
        """El feed de SPOT puede tardar en propagar un mensaje: si llega después de
        cerrar el recorrido pero dentro del margen de HORAS_SIN_SENAL, no se pierde —
        se vincula a esa asignación en vez de descartarse."""
        self.asignacion.activa = False
        self.asignacion.save(update_fields=['activa'])

        cerrada = AsignacionSpot.objects.create(asignado_por=self.admin, nombre='Recorrido recién cerrado')
        fecha_fin = timezone.now() - timedelta(minutes=10)
        AsignacionSpot.objects.filter(pk=cerrada.pk).update(
            activa=False, fecha_inicio=fecha_fin - timedelta(minutes=30), fecha_fin=fecha_fin,
        )

        mensaje_tardio = fecha_fin + timedelta(minutes=5)
        mensaje = {
            'id': 555, 'latitude': 29.51, 'longitude': -101.55, 'altitude': 500,
            'dateTime': mensaje_tardio.strftime('%Y-%m-%dT%H:%M:%S+0000'),
            'messageType': 'STOP', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()

        posicion = PosicionSpot.objects.get(spot_message_id=555)
        self.assertEqual(posicion.asignacion_id, cerrada.pk)

    @patch('apps.ganado.tasks.requests.get')
    def test_mensaje_muy_tardio_se_guarda_sin_asignacion(self, mock_get):
        """Más allá del margen de HORAS_SIN_SENAL ya no se adivina a qué recorrido
        pertenece — se guarda con asignacion=None en vez de perderse."""
        self.asignacion.activa = False
        self.asignacion.save(update_fields=['activa'])

        cerrada = AsignacionSpot.objects.create(asignado_por=self.admin, nombre='Recorrido viejo')
        fecha_fin = timezone.now() - timedelta(hours=5)
        AsignacionSpot.objects.filter(pk=cerrada.pk).update(
            activa=False, fecha_inicio=fecha_fin - timedelta(minutes=30), fecha_fin=fecha_fin,
        )

        ahora = timezone.now()
        mensaje = {
            'id': 556, 'latitude': 29.51, 'longitude': -101.55, 'altitude': 500,
            'dateTime': ahora.strftime('%Y-%m-%dT%H:%M:%S+0000'),
            'messageType': 'STOP', 'batteryState': 'GOOD',
        }
        mock_get.return_value = _mock_feed_response([mensaje])

        consultar_spot()

        posicion = PosicionSpot.objects.get(spot_message_id=556)
        self.assertIsNone(posicion.asignacion_id)

    def test_estado_muestra_ultima_posicion_sin_asignacion_activa(self):
        """Cerrar la asignación no debe borrar de /spot/estado/ la última posición conocida."""
        PosicionSpot.objects.create(
            asignacion=self.asignacion,
            spot_message_id=444,
            lat=29.51,
            lng=-101.55,
            fecha_hora_spot=timezone.now(),
            message_type='TRACK',
            bateria='GOOD',
            dentro_perimetro=True,
        )
        self.asignacion.activa = False
        self.asignacion.fecha_fin = timezone.now()
        self.asignacion.save(update_fields=['activa', 'fecha_fin'])

        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/spot/estado/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(resp.data['asignacion_activa'])
        self.assertIsNotNone(resp.data['ultima_posicion'])
        self.assertEqual(resp.data['ultima_posicion']['spot_message_id'], 444)

    @patch('django.utils.timezone.now')
    def test_total_hoy_usa_fecha_local_no_utc(self, mock_now):
        """Pasada la medianoche UTC pero aún de noche en CDMX/El Paso (UTC-6), una posición
        de 'hoy' en hora local debe contarse aunque su fecha_hora_spot ya sea de mañana en UTC."""
        ahora_utc = timezone.datetime(2026, 8, 20, 3, 0, 0, tzinfo=timezone.UTC)
        mock_now.return_value = ahora_utc

        PosicionSpot.objects.create(
            asignacion=self.asignacion,
            spot_message_id=446,
            lat=29.51,
            lng=-101.55,
            fecha_hora_spot=ahora_utc,
            message_type='STOP',
            bateria='GOOD',
            dentro_perimetro=True,
        )

        self._auth(self.admin)
        resp = self.client.get('/api/v1/ganado/spot/estado/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['total_posiciones_hoy'], 1)

    def test_posiciones_por_rango_de_fechas(self):
        ids = {}
        for dia in (1, 5, 9):
            ids[dia] = PosicionSpot.objects.create(
                spot_message_id=900 + dia, lat=29.51, lng=-101.55, message_type='TRACK',
                bateria='GOOD', dentro_perimetro=True,
                fecha_hora_spot=datetime(2026, 8, dia, 12, 0, tzinfo=dt_timezone.utc),
            ).id
        self._auth(self.admin)
        url = '/api/v1/ganado/spot/posiciones/'

        respuesta = self.client.get(url, {'desde': '2026-08-02T00:00:00Z', 'hasta': '2026-08-08T00:00:00Z'})
        self.assertEqual([p['id'] for p in respuesta.data], [ids[5]])

        respuesta = self.client.get(url, {'desde': '2026-08-02T00:00:00Z'})
        self.assertEqual([p['id'] for p in respuesta.data], [ids[5], ids[9]])

        self.assertEqual(self.client.get(url, {'desde': 'ayer'}).status_code, 400)
        self.assertEqual(self.client.get(url, {'hasta': '2026-13-40T00:00:00Z'}).status_code, 400)

    def test_crear_asignacion_requiere_nombre(self):
        self._auth(self.admin)
        resp = self.client.post(
            '/api/v1/ganado/spot/asignaciones/', {'notas': 'sin nombre'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_crear_asignacion_con_nombre_aparece_en_historial(self):
        self._auth(self.admin)
        resp = self.client.post(
            '/api/v1/ganado/spot/asignaciones/', {'nombre': 'Prueba 1 — salida principal'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['nombre'], 'Prueba 1 — salida principal')
        nueva_id = resp.data['id']

        self.client.patch(f'/api/v1/ganado/spot/asignaciones/{nueva_id}/desactivar/')

        resp = self.client.get('/api/v1/ganado/spot/asignaciones/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        nombres = [a['nombre'] for a in resp.data]
        self.assertIn('Prueba 1 — salida principal', nombres)
