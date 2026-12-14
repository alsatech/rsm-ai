import io
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.inventario.models import CategoriaInventario, MovimientoInventario, Producto, Ubicacion
from apps.proyectos.models import Proyecto
from apps.users.models import User

from .models import AdvertenciaChecklist, AlertaFlota, CambioAceite, ChecklistVehiculo, FotoChecklist, MantenimientoTraila, MovimientoVehiculo, Vehiculo
from .tasks import revisar_alertas_flota

TOTAL_VEHICULOS_PRECARGADOS = 20


def token(user):
    return str(RefreshToken.for_user(user).access_token)


def crear_usuario(username, rol):
    return User.objects.create_user(username=username, password='rsm12345', rol=rol)


def crear_vehiculo(nombre='Savana Test', kilometraje_actual=1000, tipo=Vehiculo.Tipo.CAMIONETA):
    return Vehiculo.objects.create(
        nombre=nombre,
        tipo=tipo,
        marca='GMC',
        modelo='Savana',
        anio=2009,
        color='Blanco',
        kilometraje_actual=kilometraje_actual,
    )


def imagen_test():
    buffer = io.BytesIO()
    Image.new('RGB', (10, 10)).save(buffer, format='JPEG')
    buffer.seek(0)
    buffer.name = 'foto.jpg'
    return buffer


class VehiculosPrecargadosTest(TestCase):
    def test_vehiculos_precargados_existen(self):
        self.assertEqual(Vehiculo.objects.count(), TOTAL_VEHICULOS_PRECARGADOS)


class FlotaAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_test', 'campo')
        self.admin = crear_usuario('abigail_test', 'administrador')
        self.operaciones = crear_usuario('erik_test', 'operaciones')
        self.superadmin = crear_usuario('alberto_test', 'superadmin')
        self.vehiculo = crear_vehiculo(kilometraje_actual=1000)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _checklist_data(self, tipo_reporte='salida', km_reporte='1000.00', vehiculo=None, nivel_combustible=None):
        return {
            'vehiculo': (vehiculo or self.vehiculo).id,
            'tipo_reporte': tipo_reporte,
            'km_reporte': km_reporte,
            'nivel_combustible': nivel_combustible,
            'estado_fisico': True,
            'anticongelante': True,
            'nivel_aceite_motor': True,
            'nivel_aceite_transmision': True,
        }

    def test_crear_checklist_salida(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['responsable'], self.campo.id)
        self.assertEqual(ChecklistVehiculo.objects.count(), 1)

    def test_crear_checklist_sin_gasolina_ni_km(self):
        # Ya no se elige gasolina en el formulario — se sube como foto.
        # El kilometraje también es informativo y opcional.
        self._auth(self.campo)
        data = self._checklist_data(km_reporte='', nivel_combustible=None)
        resp = self.client.post('/api/v1/flota/checklists/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(resp.data['km_reporte'])
        self.assertIsNone(resp.data['nivel_combustible'])

    def test_foto_gasolina_se_puede_subir(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        r = self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/fotos/',
            {'foto': imagen_test(), 'item': 'gasolina'},
            format='multipart',
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['item'], 'gasolina')

    def test_km_llegada_actualiza_vehiculo(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(tipo_reporte='llegada', km_reporte='1500.00'),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.vehiculo.refresh_from_db()
        self.assertEqual(self.vehiculo.kilometraje_actual, 1500)

    def test_km_llegada_no_retrocede_vehiculo(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(tipo_reporte='llegada', km_reporte='500.00'),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.vehiculo.refresh_from_db()
        self.assertEqual(self.vehiculo.kilometraje_actual, 1000)

    def test_maximo_fotos(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        for _ in range(12):
            r = self.client.post(
                f'/api/v1/flota/checklists/{checklist_id}/fotos/',
                {'foto': imagen_test()},
                format='multipart',
            )
            self.assertEqual(r.status_code, status.HTTP_201_CREATED)

        self.assertEqual(FotoChecklist.objects.filter(checklist_id=checklist_id).count(), 12)

        r = self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/fotos/',
            {'foto': imagen_test()},
            format='multipart',
        )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_foto_checklist_con_item(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        r = self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/fotos/',
            {'foto': imagen_test(), 'item': 'presion_llantas'},
            format='multipart',
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['item'], 'presion_llantas')

    def test_historial_devuelve_urls_absolutas_de_fotos(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']
        self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/fotos/',
            {'foto': imagen_test(), 'item': 'presion_llantas'},
            format='multipart',
        )

        resp = self.client.get(f'/api/v1/flota/vehiculos/{self.vehiculo.id}/historial/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        foto_url = resp.data[0]['fotos'][0]['foto']
        self.assertTrue(foto_url.startswith('http'), f'Se esperaba una URL absoluta, se obtuvo: {foto_url}')

    def test_items_aplicables_salida_camioneta_general(self):
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=self.vehiculo, tipo_reporte='salida', responsable=self.campo,
            km_reporte=1000, nivel_combustible=80,
            estado_fisico=True, anticongelante=True,
            nivel_aceite_motor=True, nivel_aceite_transmision=True,
        )
        FotoChecklist.objects.create(checklist=checklist, item='kilometraje', foto='x.jpg', uploaded_by=self.campo)
        items = checklist.items_aplicables()
        self.assertNotIn('soplado_filtro_aire', items)
        self.assertNotIn('carga_traila', items)
        self.assertIn('nivel_aceite_transmision', items)
        self.assertIn('kilometraje', items)
        self.assertEqual(checklist.total_items(), 5)
        self.assertEqual(checklist.items_verificados(), 5)

    def test_items_aplicables_salida_off_road_filtro_aire_y_traila(self):
        polaris = crear_vehiculo(nombre='Polaris Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.POLARIS)
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=polaris, tipo_reporte='salida', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        items = checklist.items_aplicables()
        self.assertIn('soplado_filtro_aire', items)
        self.assertIn('carga_traila', items)
        self.assertIn('kilometraje', items)
        self.assertNotIn('nivel_aceite_transmision', items)
        self.assertEqual(checklist.total_items(), 6)
        self.assertEqual(checklist.items_verificados(), 0)

    def test_items_aplicables_llegada_general(self):
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=self.vehiculo, tipo_reporte='llegada', responsable=self.campo,
            km_reporte=1000, nivel_combustible=80,
            estado_fisico=True, lavado=True,
        )
        self.assertEqual(checklist.items_aplicables(), ['estado_fisico', 'lavado', 'kilometraje'])
        self.assertEqual(checklist.total_items(), 3)
        self.assertEqual(checklist.items_verificados(), 2)

    def test_items_aplicables_llegada_off_road_incluye_traila(self):
        can_am = crear_vehiculo(nombre='CanAm Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.CAN_AM)
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=can_am, tipo_reporte='llegada', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        self.assertEqual(checklist.items_aplicables(), ['estado_fisico', 'lavado', 'kilometraje', 'carga_traila'])
        self.assertEqual(checklist.total_items(), 4)

    def test_kilometraje_verificado_solo_con_foto(self):
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=self.vehiculo, tipo_reporte='llegada', responsable=self.campo,
            km_reporte=1000, nivel_combustible=80, estado_fisico=True, lavado=True,
        )
        self.assertEqual(checklist.items_verificados(), 2)
        FotoChecklist.objects.create(checklist=checklist, item='kilometraje', foto='x.jpg', uploaded_by=self.campo)
        self.assertEqual(checklist.items_verificados(), 3)

    def test_gasolina_no_bloquea_salida(self):
        # Antes: gasolina < 50% bloqueaba la salida.
        # Ahora: la gasolina se sube como foto y no hay validación de mínimo — se confía en lo que el conductor reporte.
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(nivel_combustible=10),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_alerta_vencimiento_30_dias(self):
        hoy = timezone.now().date()
        vehiculo = Vehiculo.objects.create(
            nombre='Con vencimiento',
            tipo=Vehiculo.Tipo.CAMIONETA,
            marca='GMC',
            modelo='Savana',
            anio=2009,
            color='Blanco',
            kilometraje_actual=0,
            fecha_vencimiento_tenencia=hoy + timezone.timedelta(days=15),
        )
        alertas = AlertaFlota.objects.filter(
            vehiculo=vehiculo, tipo=AlertaFlota.Tipo.VENCIMIENTO_TENENCIA,
        )
        self.assertEqual(alertas.count(), 1)

    def test_campo_no_puede_validar(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        resp = self.client.patch(
            f'/api/v1/flota/checklists/{checklist_id}/', {'validado': True}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_puede_validar(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        self._auth(self.admin)
        resp = self.client.patch(
            f'/api/v1/flota/checklists/{checklist_id}/', {'validado': True}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['validado'])
        self.assertEqual(resp.data['validado_por'], self.admin.id)

    def test_erik_puede_editar_vehiculo(self):
        self._auth(self.operaciones)
        resp = self.client.patch(
            f'/api/v1/flota/vehiculos/{self.vehiculo.id}/', {'notas': 'Revisar frenos'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['notas'], 'Revisar frenos')

    def test_campo_no_puede_editar_vehiculo(self):
        self._auth(self.campo)
        resp = self.client.patch(
            f'/api/v1/flota/vehiculos/{self.vehiculo.id}/', {'notas': 'Revisar frenos'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_solo_superadmin_elimina_vehiculo(self):
        self._auth(self.operaciones)
        resp = self.client.delete(f'/api/v1/flota/vehiculos/{self.vehiculo.id}/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.superadmin)
        resp = self.client.delete(f'/api/v1/flota/vehiculos/{self.vehiculo.id}/')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_llanta_cambiada_removida_del_modelo(self):
        # Antes había un campo booleano para "se cambió la llanta completa".
        # Ahora todo (incluida la llanta) se sube como foto de evidencia, sin campo dedicado.
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertNotIn('llanta_cambiada', resp.data)
        self.assertNotIn('presion_llantas', resp.data)

    def test_moto_sin_kilometraje(self):
        moto = crear_vehiculo(nombre='Moto Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.MOTO)
        checklist_salida = ChecklistVehiculo.objects.create(
            vehiculo=moto, tipo_reporte='salida', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        self.assertNotIn('kilometraje', checklist_salida.items_aplicables())

        checklist_llegada = ChecklistVehiculo.objects.create(
            vehiculo=moto, tipo_reporte='llegada', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        self.assertNotIn('kilometraje', checklist_llegada.items_aplicables())

    def test_cuatrimoto_registra_horometro(self):
        # Las "motos" reales de la reserva (Moto roja, Moto azul) están dadas de alta como
        # cuatrimoto y sí registran horómetro (Vehiculo.TIPOS_HORAS), a diferencia de "moto".
        cuatrimoto = crear_vehiculo(nombre='Moto Roja Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.CUATRIMOTO)
        self.assertEqual(cuatrimoto.unidad_medicion, 'hrs')
        checklist_salida = ChecklistVehiculo.objects.create(
            vehiculo=cuatrimoto, tipo_reporte='salida', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        items = checklist_salida.items_aplicables()
        self.assertIn('kilometraje', items)  # mismo ítem/foto, guarda horas en vez de km
        self.assertIn('soplado_filtro_aire', items)  # sigue siendo off-road para lo demás
        self.assertIn('carga_traila', items)

        checklist_llegada = ChecklistVehiculo.objects.create(
            vehiculo=cuatrimoto, tipo_reporte='llegada', responsable=self.campo,
            km_reporte=0, nivel_combustible=80,
        )
        self.assertIn('kilometraje', checklist_llegada.items_aplicables())

    def test_no_puede_salir_vehiculo_en_taller(self):
        vehiculo_taller = crear_vehiculo(nombre='En Taller Test', kilometraje_actual=1000)
        vehiculo_taller.estado = Vehiculo.Estado.EN_TALLER
        vehiculo_taller.save(update_fields=['estado'])

        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(vehiculo=vehiculo_taller),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('vehiculo', resp.data)

    def test_no_puede_salir_vehiculo_de_baja(self):
        vehiculo_baja = crear_vehiculo(nombre='De Baja Test', kilometraje_actual=1000)
        vehiculo_baja.estado = Vehiculo.Estado.DE_BAJA
        vehiculo_baja.save(update_fields=['estado'])

        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(vehiculo=vehiculo_baja),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_puede_llegar_vehiculo_en_taller(self):
        vehiculo_taller = crear_vehiculo(nombre='En Taller Llegada Test', kilometraje_actual=1000)
        vehiculo_taller.estado = Vehiculo.Estado.EN_TALLER
        vehiculo_taller.save(update_fields=['estado'])

        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(vehiculo=vehiculo_taller, tipo_reporte='llegada'),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_resumen_incluye_checklists_sin_validar(self):
        self._auth(self.campo)
        self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')

        self._auth(self.admin)
        resp = self.client.get('/api/v1/flota/resumen/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['checklists_sin_validar'], 1)

    def test_items_aplicables_traila_simplificado(self):
        traila = Vehiculo.objects.create(
            nombre='Traila Checklist Test', tipo=Vehiculo.Tipo.TRAILA, marca='Fabricada', modelo='4x5',
            color='', kilometraje_actual=0,
        )
        checklist = ChecklistVehiculo.objects.create(
            vehiculo=traila, tipo_reporte='salida', responsable=self.campo,
            km_reporte=0, nivel_combustible=0,
            limpieza=True, sin_herramientas=True, sin_carga=True,
        )
        self.assertEqual(
            checklist.items_aplicables(), ['limpieza', 'sin_herramientas', 'sin_carga']
        )
        self.assertEqual(checklist.total_items(), 3)
        self.assertEqual(checklist.items_verificados(), 3)

    def test_traila_no_requiere_medio_tanque(self):
        traila = Vehiculo.objects.create(
            nombre='Traila Sin Gasolina Test', tipo=Vehiculo.Tipo.TRAILA, marca='Fabricada', modelo='4x5',
            color='', kilometraje_actual=0,
        )
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/flota/checklists/',
            self._checklist_data(vehiculo=traila, km_reporte='0', nivel_combustible=0),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_polaris_puede_seleccionar_traila_4x5(self):
        polaris = crear_vehiculo(nombre='Polaris Traila Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.POLARIS)
        traila = Vehiculo.objects.create(
            nombre='Traila 4x5 Test', tipo=Vehiculo.Tipo.TRAILA, marca='Fabricada', modelo='4x5',
            color='', kilometraje_actual=0,
        )
        self._auth(self.campo)
        data = self._checklist_data(vehiculo=polaris)
        data['traila'] = traila.id
        resp = self.client.post('/api/v1/flota/checklists/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['traila'], traila.id)

    def test_traila_debe_ser_4x5(self):
        polaris = crear_vehiculo(nombre='Polaris Traila Test 2', kilometraje_actual=0, tipo=Vehiculo.Tipo.POLARIS)
        traila_grande = Vehiculo.objects.create(
            nombre='Traila Grande Test', tipo=Vehiculo.Tipo.TRAILA, marca='Fabricada', modelo='6x8',
            color='', kilometraje_actual=0,
        )
        self._auth(self.campo)
        data = self._checklist_data(vehiculo=polaris)
        data['traila'] = traila_grande.id
        resp = self.client.post('/api/v1/flota/checklists/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('traila', resp.data)

    def test_admin_puede_agregar_advertencia(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        self._auth(self.admin)
        resp = self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/advertencias/',
            {'motivo': 'Llegó con el filtro de aire sucio, favor de sopletearlo la próxima vez.'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['creada_por'], self.admin.id)
        self.assertEqual(AdvertenciaChecklist.objects.filter(checklist_id=checklist_id).count(), 1)

    def test_campo_no_puede_agregar_advertencia(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        resp = self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/advertencias/',
            {'motivo': 'No debería poder crear esto.'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_advertencia_no_bloquea_validacion(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/checklists/', self._checklist_data(), format='json')
        checklist_id = resp.data['id']

        self._auth(self.admin)
        self.client.post(
            f'/api/v1/flota/checklists/{checklist_id}/advertencias/',
            {'motivo': 'Revisar nivel de aceite la próxima vez.'},
            format='json',
        )
        resp = self.client.patch(
            f'/api/v1/flota/checklists/{checklist_id}/', {'validado': True}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['validado'])

    def test_resolver_alerta(self):
        alerta = AlertaFlota.objects.create(
            vehiculo=self.vehiculo,
            tipo=AlertaFlota.Tipo.MANTENIMIENTO_GENERAL,
            descripcion='Revisión general',
        )
        self._auth(self.admin)
        resp = self.client.patch(
            f'/api/v1/flota/alertas/{alerta.id}/resolver/', {'notas': 'Listo'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        alerta.refresh_from_db()
        self.assertTrue(alerta.resuelta)
        self.assertFalse(alerta.activa)
        self.assertEqual(alerta.resuelta_por, self.admin)

    def test_resumen_flota(self):
        self._auth(self.admin)
        resp = self.client.get('/api/v1/flota/resumen/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('vehiculos_activos', resp.data)
        self.assertIn('alertas_activas', resp.data)

    def test_incidencia_previa_en_salida(self):
        # En SALIDA el usuario puede reportar daños preexistentes para deslindarse.
        self._auth(self.campo)
        data = self._checklist_data(tipo_reporte='salida')
        data['incidencia_previa'] = 'La defensa delantera ya estaba rayada cuando lo saqué.'
        resp = self.client.post('/api/v1/flota/checklists/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['incidencia_previa'], data['incidencia_previa'])

        # La foto de la incidencia se sube como evidencia.
        cid = resp.data['id']
        r = self.client.post(
            f'/api/v1/flota/checklists/{cid}/fotos/',
            {'foto': imagen_test(), 'item': 'incidencia_previa', 'descripcion': 'Foto del rayón'},
            format='multipart',
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['item'], 'incidencia_previa')

    def test_incidencia_nueva_en_llegada(self):
        # En LLEGADA el usuario reporta daños nuevos / choques ocurridos durante el uso.
        self._auth(self.campo)
        data = self._checklist_data(tipo_reporte='llegada')
        data['incidencia_nueva'] = 'Choque contra el portón del corral, espejo derecho roto.'
        resp = self.client.post('/api/v1/flota/checklists/', data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['incidencia_nueva'], data['incidencia_nueva'])

        cid = resp.data['id']
        r = self.client.post(
            f'/api/v1/flota/checklists/{cid}/fotos/',
            {'foto': imagen_test(), 'item': 'incidencia_nueva'},
            format='multipart',
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['item'], 'incidencia_nueva')


class IncidenciasAPITest(APITestCase):
    """Tests del endpoint GET /api/v1/flota/incidencias/ — historial administrativo."""

    def setUp(self):
        self.campo = crear_usuario('chino_test', 'campo')
        self.admin = crear_usuario('abigail_test', 'administrador')
        self.operaciones = crear_usuario('erik_test', 'operaciones')
        self.vehiculo = crear_vehiculo(kilometraje_actual=1000)
        self.otro_vehiculo = crear_vehiculo(nombre='Otra Savana', kilometraje_actual=500)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_checklist(self, **overrides):
        data = {
            'vehiculo': self.vehiculo.id,
            'tipo_reporte': 'salida',
            'km_reporte': '1000.00',
            'nivel_combustible': None,
            'estado_fisico': True,
            'anticongelante': True,
            'nivel_aceite_motor': True,
            'nivel_aceite_transmision': True,
        }
        data.update(overrides)
        return self.client.post('/api/v1/flota/checklists/', data, format='json')

    def test_incidencias_endpoint_retorna_solo_checklists_con_incidencia(self):
        self._auth(self.campo)
        # 1 con incidencia previa (salida)
        r1 = self._crear_checklist(incidencia_previa='Espejo derecho ya traía roto.')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        # 1 con incidencia nueva (llegada)
        r2 = self._crear_checklist(tipo_reporte='llegada', incidencia_nueva='Choqué contra el portón.')
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        # 1 sin incidencia — NO debe aparecer
        r3 = self._crear_checklist(tipo_reporte='llegada')
        self.assertEqual(r3.status_code, status.HTTP_201_CREATED)

        # Solo el admin/superadmin puede ver el endpoint
        self._auth(self.admin)
        resp = self.client.get('/api/v1/flota/incidencias/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 2)

    def test_incidencias_endpoint_filtra_por_tipo_y_vehiculo(self):
        self._auth(self.campo)
        # Previa en vehiculo A
        self._crear_checklist(incidencia_previa='Previa en A')
        # Nueva en vehiculo A
        self._crear_checklist(tipo_reporte='llegada', incidencia_nueva='Nueva en A')
        # Nueva en vehiculo B
        r_b = self._crear_checklist(
            vehiculo=self.otro_vehiculo.id,
            tipo_reporte='llegada',
            incidencia_nueva='Nueva en B',
        )
        self.assertEqual(r_b.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin)

        # Filtro tipo=previa → solo 1
        resp = self.client.get('/api/v1/flota/incidencias/', {'tipo': 'previa'})
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['incidencia_previa'], 'Previa en A')

        # Filtro tipo=nueva → 2
        resp = self.client.get('/api/v1/flota/incidencias/', {'tipo': 'nueva'})
        self.assertEqual(len(resp.data), 2)

        # Filtro vehiculo B → solo 1
        resp = self.client.get(
            '/api/v1/flota/incidencias/',
            {'tipo': 'nueva', 'vehiculo': self.otro_vehiculo.id},
        )
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['incidencia_nueva'], 'Nueva en B')

    def test_incidencias_endpoint_bloquea_para_no_admin(self):
        self._auth(self.campo)
        self._crear_checklist(incidencia_previa='Alta')

        # Campo y operaciones NO pueden ver el historial
        for user in (self.campo, self.operaciones):
            self._auth(user)
            resp = self.client.get('/api/v1/flota/incidencias/')
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_resumen_incluye_incidencias_total(self):
        self._auth(self.campo)
        self._crear_checklist(incidencia_previa='Una')
        self._crear_checklist(tipo_reporte='llegada', incidencia_nueva='Dos')
        self._crear_checklist(tipo_reporte='llegada')  # sin incidencia

        self._auth(self.admin)
        resp = self.client.get('/api/v1/flota/resumen/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['incidencias_total'], 2)


class CambioAceiteAPITest(APITestCase):
    """Bitácora manual de cambios de aceite — POST /cambios-aceite/, GET filtrado por vehículo."""

    def setUp(self):
        self.campo = crear_usuario('chino_test', 'campo')
        self.admin = crear_usuario('abigail_test', 'administrador')
        self.operaciones = crear_usuario('erik_test', 'operaciones')
        self.superadmin = crear_usuario('alberto_test', 'superadmin')
        self.vehiculo = crear_vehiculo(kilometraje_actual=1000)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_admin_y_operaciones_pueden_registrar_cambio(self):
        for user in (self.admin, self.operaciones, self.superadmin):
            self._auth(user)
            resp = self.client.post('/api/v1/flota/cambios-aceite/', {
                'vehiculo': self.vehiculo.id,
                'fecha': '2026-08-15',
                'estado': 'realizado',
                'km_horas': '1000.00',
                'observaciones': 'Se realizó cambio de aceite',
            }, format='json')
            self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
            self.assertEqual(resp.data['registrado_por'], user.id)
            self.assertEqual(resp.data['unidad'], 'km')

    def test_campo_no_puede_registrar_cambio(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/flota/cambios-aceite/', {
            'vehiculo': self.vehiculo.id, 'fecha': '2026-08-15', 'estado': 'realizado',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cuatrimoto_y_polaris_registran_horas(self):
        cuatrimoto = crear_vehiculo(nombre='Moto Roja Test', kilometraje_actual=0, tipo=Vehiculo.Tipo.CUATRIMOTO)
        self._auth(self.admin)
        resp = self.client.post('/api/v1/flota/cambios-aceite/', {
            'vehiculo': cuatrimoto.id, 'fecha': '2026-08-15', 'estado': 'realizado', 'km_horas': '42.2',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['unidad'], 'hrs')

    def test_registrar_realizado_resuelve_alerta_activa(self):
        AlertaFlota.objects.create(
            vehiculo=self.vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE,
            descripcion='Toca cambio de aceite', km_alerta=1000,
        )
        self._auth(self.admin)
        resp = self.client.post('/api/v1/flota/cambios-aceite/', {
            'vehiculo': self.vehiculo.id, 'fecha': '2026-08-15', 'estado': 'realizado', 'km_horas': '1000',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        alerta = AlertaFlota.objects.get(vehiculo=self.vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE)
        self.assertTrue(alerta.resuelta)
        self.assertFalse(alerta.activa)
        self.assertEqual(alerta.resuelta_por, self.admin)

    def test_registrar_pendiente_no_resuelve_alerta(self):
        AlertaFlota.objects.create(
            vehiculo=self.vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE,
            descripcion='Toca cambio de aceite', km_alerta=1000,
        )
        self._auth(self.operaciones)
        self.client.post('/api/v1/flota/cambios-aceite/', {
            'vehiculo': self.vehiculo.id, 'fecha': '2026-08-15', 'estado': 'en_reparacion',
            'observaciones': 'En reparación en Cd. Acuña, pendiente fecha.',
        }, format='json')

        alerta = AlertaFlota.objects.get(vehiculo=self.vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE)
        self.assertFalse(alerta.resuelta)
        self.assertTrue(alerta.activa)

    def test_filtra_por_vehiculo(self):
        otro_vehiculo = crear_vehiculo(nombre='Otra Savana', kilometraje_actual=500)
        CambioAceite.objects.create(
            vehiculo=self.vehiculo, fecha='2026-08-15', estado='realizado',
            km_horas=1000, registrado_por=self.admin,
        )
        CambioAceite.objects.create(
            vehiculo=otro_vehiculo, fecha='2026-08-10', estado='realizado',
            km_horas=500, registrado_por=self.admin,
        )
        self._auth(self.campo)
        resp = self.client.get('/api/v1/flota/cambios-aceite/', {'vehiculo': self.vehiculo.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['vehiculo'], self.vehiculo.id)


class CambioAceiteTaskTest(TestCase):
    """Celery revisar_alertas_flota — la bitácora CambioAceite es la fuente de verdad."""

    def setUp(self):
        self.usuario = crear_usuario('abigail_test', 'administrador')

    def test_alerta_se_genera_al_superar_intervalo_desde_ultimo_cambio_realizado(self):
        vehiculo = crear_vehiculo(kilometraje_actual=6000, tipo=Vehiculo.Tipo.CAMIONETA)
        CambioAceite.objects.create(
            vehiculo=vehiculo, fecha='2026-01-01', estado='realizado',
            km_horas=1000, registrado_por=self.usuario,
        )  # 6000 - 1000 = 5000 >= KM_INTERVALO_ACEITE

        revisar_alertas_flota()

        self.assertTrue(
            AlertaFlota.objects.filter(vehiculo=vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE).exists()
        )

    def test_no_genera_alerta_si_no_se_alcanza_el_intervalo(self):
        vehiculo = crear_vehiculo(kilometraje_actual=4000, tipo=Vehiculo.Tipo.CAMIONETA)
        CambioAceite.objects.create(
            vehiculo=vehiculo, fecha='2026-01-01', estado='realizado',
            km_horas=0, registrado_por=self.usuario,
        )

        revisar_alertas_flota()

        self.assertFalse(
            AlertaFlota.objects.filter(vehiculo=vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE).exists()
        )

    def test_registro_pendiente_no_cuenta_como_base(self):
        # Un registro "pendiente"/"en_reparacion" no debe usarse como base del intervalo —
        # solo un "realizado" resetea el conteo (ver tabla real: motos con horas pendientes).
        vehiculo = crear_vehiculo(kilometraje_actual=6000, tipo=Vehiculo.Tipo.CAMIONETA)
        CambioAceite.objects.create(
            vehiculo=vehiculo, fecha='2026-08-01', estado='pendiente',
            km_horas=5900, registrado_por=self.usuario,
        )
        # Sin ningún "realizado" previo, la base es 0 — 6000km ya superan el intervalo.
        revisar_alertas_flota()

        self.assertTrue(
            AlertaFlota.objects.filter(vehiculo=vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE).exists()
        )

    def test_horometro_cuatrimoto_polaris_can_am_usa_intervalo_de_horas(self):
        for tipo in (Vehiculo.Tipo.CUATRIMOTO, Vehiculo.Tipo.POLARIS, Vehiculo.Tipo.CAN_AM):
            vehiculo = crear_vehiculo(nombre=f'{tipo} Test', kilometraje_actual=250, tipo=tipo)
            CambioAceite.objects.create(
                vehiculo=vehiculo, fecha='2026-01-01', estado='realizado',
                km_horas=40, registrado_por=self.usuario,
            )  # 250 - 40 = 210hrs >= HORAS_INTERVALO_ACEITE (200)

            revisar_alertas_flota()

            self.assertTrue(
                AlertaFlota.objects.filter(vehiculo=vehiculo, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE).exists(),
                f'{tipo} debería generar alerta por horómetro',
            )

    def test_moto_sin_registro_no_genera_alerta_cambio_aceite(self):
        moto = crear_vehiculo(nombre='Moto Calle Test', kilometraje_actual=99999, tipo=Vehiculo.Tipo.MOTO)
        revisar_alertas_flota()
        self.assertFalse(
            AlertaFlota.objects.filter(vehiculo=moto, tipo=AlertaFlota.Tipo.CAMBIO_ACEITE).exists()
        )


class MantenimientoTrailaAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('campo_mtto', 'campo')
        self.inventario = crear_usuario('inv_mtto', 'inventario')
        self.traila = Vehiculo.objects.create(
            nombre='Traila Mtto Test', tipo=Vehiculo.Tipo.TRAILA, marca='Fabricada', modelo='4x5',
            kilometraje_actual=0,
        )
        self.camioneta = crear_vehiculo(nombre='Camioneta Mtto Test')

    def _post(self, user, vehiculo, n_fotos=2):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')
        data = {'vehiculo': vehiculo.id, 'fotos': [imagen_test() for _ in range(n_fotos)]}
        return self.client.post('/api/v1/flota/mantenimientos/', data, format='multipart')

    def test_crea_mantenimiento_con_fotos_y_responsable(self):
        resp = self._post(self.campo, self.traila)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['responsable'], self.campo.id)
        self.assertEqual(len(resp.data['fotos']), 2)
        self.assertEqual(MantenimientoTraila.objects.count(), 1)

    def test_sin_fotos_es_rechazado(self):
        resp = self._post(self.campo, self.traila, n_fotos=0)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(MantenimientoTraila.objects.count(), 0)

    def test_solo_aplica_a_trailas(self):
        resp = self._post(self.campo, self.camioneta)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rol_sin_permiso_no_puede_crear(self):
        resp = self._post(self.inventario, self.traila)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_lista_filtra_por_vehiculo(self):
        self._post(self.campo, self.traila)
        resp = self.client.get(f'/api/v1/flota/mantenimientos/?vehiculo={self.traila.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)


class ProyectosDisponiblesAPITest(APITestCase):
    url = '/api/v1/flota/proyectos-disponibles/'

    def setUp(self):
        self.campo = crear_usuario('chino_proy', 'campo')
        self.inventario = crear_usuario('inv_proy', 'inventario')
        erik = crear_usuario('erik_proy', 'operaciones')
        for nombre, estado in (('Cercas', 'en_progreso'), ('Caminos', 'borrador'), ('Viejo', 'completado'), ('Nulo', 'cancelado')):
            Proyecto.objects.create(
                nombre=nombre, descripcion='x', estado=estado, presupuesto_total=1000,
                creado_por=erik, asignado_a=erik,
            )

    def test_campo_ve_solo_vigentes_sin_datos_sensibles(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.campo)}')
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([p['nombre'] for p in res.data], ['Caminos', 'Cercas'])
        self.assertEqual(set(res.data[0]), {'id', 'folio', 'nombre'})

    def test_rol_sin_checklist_no_accede(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.inventario)}')
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)


class MovimientoVehiculoAPITest(APITestCase):
    url = '/api/v1/flota/movimientos/'

    def setUp(self):
        self.campo = crear_usuario('chino_mov', 'campo')
        self.admin = crear_usuario('abigail_mov', 'administrador')
        self.vehiculo = crear_vehiculo()
        self.payload = {
            'vehiculo': self.vehiculo.id, 'fecha': '2026-12-01', 'concepto': 'Frenos',
            'solicitado_por': 'Chino', 'motivo': 'Rechinaban', 'uso_piezas': False,
        }

    def _post(self, user, **cambios):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')
        return self.client.post(self.url, {**self.payload, **cambios}, format='json')

    def test_registra_movimiento(self):
        res = self._post(self.admin)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(MovimientoVehiculo.objects.get().registrado_por, self.admin)

    def _producto(self, ubicacion='taller', stock='5', codigo='TAL-900'):
        cat, _ = CategoriaInventario.objects.get_or_create(nombre='Refacciones test')
        ub, _ = Ubicacion.objects.get_or_create(nombre=ubicacion)
        return Producto.objects.create(codigo=codigo, descripcion=f'Balata {codigo}', categoria=cat, ubicacion=ub, stock_actual=Decimal(stock))

    def test_usar_piezas_exige_elegir_al_menos_una(self):
        self.assertEqual(self._post(self.admin, uso_piezas=True).status_code, status.HTTP_400_BAD_REQUEST)

    def test_pieza_del_taller_descuenta_stock_y_crea_salida_ligada_al_vehiculo(self):
        p = self._producto()
        res = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': p.id, 'cantidad': '2'}])
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p.refresh_from_db()
        self.assertEqual(p.stock_actual, Decimal('3'))
        salida = MovimientoInventario.objects.get()
        self.assertEqual((salida.tipo, salida.cantidad, salida.vehiculo_id, salida.responsable), ('salida', Decimal('2'), self.vehiculo.id, self.admin))
        self.assertEqual(res.data['piezas_usadas'][0]['codigo'], 'TAL-900')
        self.assertEqual(MovimientoVehiculo.objects.get().piezas_usadas.get().movimiento_inventario, salida)

    def test_piezas_repetidas_se_suman_y_se_valida_el_total_contra_el_stock(self):
        p = self._producto(stock='3')
        res = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': p.id, 'cantidad': '2'}, {'producto': p.id, 'cantidad': '2'}])
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        p.refresh_from_db()
        self.assertEqual(p.stock_actual, Decimal('3'))
        self.assertFalse(MovimientoVehiculo.objects.exists())  # todo se revierte
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_falla_una_pieza_no_descuenta_ninguna(self):
        ok, poco = self._producto(codigo='TAL-901'), self._producto(codigo='TAL-902', stock='1')
        res = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': ok.id, 'cantidad': '1'}, {'producto': poco.id, 'cantidad': '5'}])
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        ok.refresh_from_db()
        self.assertEqual(ok.stock_actual, Decimal('5'))
        self.assertFalse(MovimientoVehiculo.objects.exists())

    def test_solo_piezas_del_taller(self):
        otra = self._producto(ubicacion='hangar', codigo='HNG-900')
        res = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': otra.id, 'cantidad': '1'}])
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sin_piezas_ignora_los_items(self):
        p = self._producto()
        res = self._post(self.admin, uso_piezas=False, piezas_items=[{'producto': p.id, 'cantidad': '1'}])
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        p.refresh_from_db()
        self.assertEqual(p.stock_actual, Decimal('5'))

    def test_piezas_ligadas_a_otro_vehiculo_se_rechazan_y_las_universales_o_propias_se_aceptan(self):
        otro = crear_vehiculo(nombre='Otra camioneta')
        ajena, propia, universal = self._producto(codigo='TAL-920'), self._producto(codigo='TAL-921'), self._producto(codigo='TAL-922')
        ajena.vehiculos.add(otro)
        propia.vehiculos.add(self.vehiculo, otro)
        res = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': ajena.id, 'cantidad': '1'}])
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        ok = self._post(self.admin, uso_piezas=True, piezas_items=[{'producto': propia.id, 'cantidad': '1'}, {'producto': universal.id, 'cantidad': '1'}])
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED, ok.data)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.admin)}')
        lista = self.client.get(f'/api/v1/flota/piezas-taller/?vehiculo={self.vehiculo.id}')
        self.assertEqual(sorted(x['codigo'] for x in lista.data), ['TAL-921', 'TAL-922'])

    def test_externo_exige_costo_y_proveedor_e_interno_los_ignora(self):
        from apps.proveedores.models import Proveedor
        taller = Proveedor.objects.create(nombre='Taller El Güero', tipo='servicio', created_by=self.admin)
        self.assertEqual(self._post(self.admin, tipo_mantenimiento='externo').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._post(self.admin, tipo_mantenimiento='externo', costo='800').status_code, status.HTTP_400_BAD_REQUEST)
        ok = self._post(self.admin, tipo_mantenimiento='externo', costo='800', proveedor=taller.id)
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED, ok.data)
        self.assertEqual(ok.data['proveedor_nombre'], 'Taller El Güero')
        interno = self._post(self.admin, tipo_mantenimiento='interno', costo='800', proveedor=taller.id)
        self.assertEqual((interno.data['costo'], interno.data['proveedor']), (None, None))

    def test_factura_se_agrega_despues_solo_en_externos(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.proveedores.models import Proveedor
        taller = Proveedor.objects.create(nombre='Mecánico Pepe', tipo='servicio', created_by=self.admin)
        ext = self._post(self.admin, tipo_mantenimiento='externo', costo='500', proveedor=taller.id).data['id']
        interno = self._post(self.admin).data['id']
        archivo = lambda: SimpleUploadedFile('f.pdf', b'%PDF-1.4 x')  # noqa: E731
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.admin)}')
        self.assertEqual(self.client.patch(f'{self.url}{interno}/', {'costo': '10', 'factura': archivo()}, format='multipart').status_code, 400)
        r = self.client.patch(f'{self.url}{ext}/', {'factura': archivo()}, format='multipart')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['factura_url'])
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.campo)}')
        self.assertEqual(self.client.patch(f'{self.url}{ext}/', {'costo': '1'}, format='json').status_code, 403)

    def test_lista_de_piezas_del_taller(self):
        self._producto(codigo='TAL-910')
        self._producto(codigo='TAL-911', stock='0')   # sin stock: no aparece
        self._producto(ubicacion='hangar', codigo='HNG-910')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.admin)}')
        res = self.client.get('/api/v1/flota/piezas-taller/')
        self.assertEqual([x['codigo'] for x in res.data], ['TAL-910'])
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.campo)}')
        self.assertEqual(self.client.get('/api/v1/flota/piezas-taller/').status_code, status.HTTP_403_FORBIDDEN)

    def test_campo_no_registra(self):
        self.assertEqual(self._post(self.campo).status_code, status.HTTP_403_FORBIDDEN)
