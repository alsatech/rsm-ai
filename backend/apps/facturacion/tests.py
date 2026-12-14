import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.models import User

from .duplicados import factura_de
from .excel import generar_excel_relacion
from .models import Factura


def token(user):
    return str(RefreshToken.for_user(user).access_token)


def crear_usuario(username, rol):
    return User.objects.create_user(username=username, password='rsm12345', rol=rol)


class FacturacionAPITest(APITestCase):
    def setUp(self):
        self.superadmin = crear_usuario('minerva_test', 'superadmin')
        self.administrador = crear_usuario('alexia_test', 'administrador')
        self.operaciones = crear_usuario('erik_test', 'operaciones')
        self.campo = crear_usuario('chino_test', 'campo')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_factura(self, **overrides):
        data = {
            'numero_factura': 'FGTC-3048',
            'fecha': '2026-05-24',
            'concepto': 'Grupo Tec Computadoras',
            'importe': '1500.00',
            'modulo_origen': 'inventario',
        }
        data.update(overrides)
        # Cada llamada es una factura distinta: folio propio y motivo para las que coinciden en importe y fecha.
        self._n = getattr(self, '_n', 0) + 1
        data.setdefault('motivo_no_duplicado', 'Factura distinta (prueba)')
        if 'numero_factura' not in overrides:
            data['numero_factura'] = f'FGTC-{3048 + self._n}'
        self._auth(self.administrador)
        return self.client.post('/api/v1/facturacion/facturas/', data, format='json')

    def test_folio_autogenerado(self):
        resp1 = self._crear_factura()
        resp2 = self._crear_factura()
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp1.data['folio_interno'].startswith('FAC'))
        self.assertNotEqual(resp1.data['folio_interno'], resp2.data['folio_interno'])

    def test_mes_reporte_autocalculado(self):
        resp = self._crear_factura(fecha='2026-05-24')
        self.assertEqual(resp.data['mes_reporte'], '2026-05')

        resp_otro = self._crear_factura(fecha='2026-12-01')
        self.assertEqual(resp_otro.data['mes_reporte'], '2026-12')

    def test_excel_generado_con_formato_correcto(self):
        self._crear_factura(fecha='2026-05-24', numero_factura='FGTC-3048', concepto='Grupo Tec', importe='1500.00')
        self._crear_factura(fecha='2026-05-02', numero_factura='100126040083136', concepto='Combustibles de Acuña', importe='2500.50')

        facturas = Factura.objects.filter(mes_reporte='2026-05').order_by('fecha')
        wb, total = generar_excel_relacion(facturas)
        ws = wb.active

        self.assertEqual(ws['A2'].value, 'FECHA')
        self.assertEqual(ws['B2'].value, 'FACTURA')
        self.assertEqual(ws['C2'].value, 'CONCEPTO')
        self.assertEqual(ws['D2'].value, 'IMPORTE')

        self.assertEqual(ws['A3'].value, '02-May-26')
        self.assertEqual(ws['B3'].value, '100126040083136')
        self.assertEqual(ws['A4'].value, '24-May-26')

    def test_suma_total_correcta(self):
        self._crear_factura(fecha='2026-05-24', importe='1500.00')
        self._crear_factura(fecha='2026-05-02', importe='2500.50')

        facturas = Factura.objects.filter(mes_reporte='2026-05').order_by('fecha')
        wb, total = generar_excel_relacion(facturas)
        ws = wb.active

        self.assertEqual(total, 4000.50)
        self.assertEqual(ws['C5'].value, 'SUMA')
        self.assertEqual(ws['D5'].value, 4000.50)

    def test_solo_superadmin_genera_relacion(self):
        self._crear_factura(fecha='2026-05-24', importe='1500.00')

        self._auth(self.administrador)
        resp_admin = self.client.post('/api/v1/facturacion/relaciones/generar/', {'mes': '2026-05'}, format='json')
        self.assertEqual(resp_admin.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.superadmin)
        resp_ok = self.client.post('/api/v1/facturacion/relaciones/generar/', {'mes': '2026-05'}, format='json')
        self.assertEqual(resp_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_ok.data['numero_facturas'], 1)
        self.assertTrue(resp_ok.data['archivo_excel'])

    def test_campo_y_operaciones_no_acceden_a_facturas(self):
        self._crear_factura(fecha='2026-05-24', importe='1500.00')

        self._auth(self.campo)
        resp_campo = self.client.get('/api/v1/facturacion/facturas/')
        self.assertEqual(resp_campo.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.operaciones)
        resp_ops = self.client.get('/api/v1/facturacion/facturas/')
        self.assertEqual(resp_ops.status_code, status.HTTP_403_FORBIDDEN)

    def test_resumen_visible_para_operaciones(self):
        self._crear_factura(fecha='2026-05-24', importe='1500.00')

        self._auth(self.operaciones)
        resp = self.client.get('/api/v1/facturacion/resumen/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_relacion_regenerada_actualiza_totales(self):
        self._crear_factura(fecha='2026-05-24', importe='1500.00')
        self._auth(self.superadmin)
        resp1 = self.client.post('/api/v1/facturacion/relaciones/generar/', {'mes': '2026-05'}, format='json')
        self.assertEqual(resp1.data['total'], '1500.00')

        self._crear_factura(fecha='2026-05-02', importe='500.00')
        self._auth(self.superadmin)
        resp2 = self.client.post('/api/v1/facturacion/relaciones/generar/', {'mes': '2026-05'}, format='json')
        self.assertEqual(resp2.data['total'], '2000.00')
        self.assertEqual(resp2.data['numero_facturas'], 2)

        resp_lista = self.client.get('/api/v1/facturacion/relaciones/')
        self.assertEqual(len(resp_lista.data), 1)


class MesReporteManualTest(APITestCase):
    def setUp(self):
        self.user = crear_usuario('minerva_mes', 'superadmin')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.user)}')
        self.base = {'numero_factura': 'F-1', 'fecha': '2026-11-20', 'concepto': 'Refacciones', 'importe': '100'}

    def test_por_defecto_sigue_a_la_fecha(self):
        r = self.client.post('/api/v1/facturacion/facturas/', self.base, format='json')
        self.assertEqual((r.data['mes_reporte'], r.data['mes_reporte_manual']), ('2026-11', False))
        r2 = self.client.patch(f'/api/v1/facturacion/facturas/{r.data["id"]}/', {'fecha': '2026-10-05'}, format='json')
        self.assertEqual(r2.data['mes_reporte'], '2026-10')

    def test_mes_manual_se_conserva_aunque_cambie_la_fecha(self):
        r = self.client.post('/api/v1/facturacion/facturas/', {**self.base, 'mes_reporte': '2026-12'}, format='json')
        self.assertEqual((r.data['fecha'], r.data['mes_reporte'], r.data['mes_reporte_manual']), ('2026-11-20', '2026-12', True))
        r2 = self.client.patch(f'/api/v1/facturacion/facturas/{r.data["id"]}/', {'fecha': '2026-11-25'}, format='json')
        self.assertEqual(r2.data['mes_reporte'], '2026-12')
        self.assertEqual(self.client.get('/api/v1/facturacion/facturas/?mes=2026-12').data[0]['id'], r.data['id'])
        self.assertEqual(self.client.get('/api/v1/facturacion/facturas/?mes=2026-11').data, [])
        # volver al mes de la fecha (o vacío) la devuelve al modo automático
        r3 = self.client.patch(f'/api/v1/facturacion/facturas/{r.data["id"]}/', {'mes_reporte': ''}, format='json')
        self.assertEqual((r3.data['mes_reporte'], r3.data['mes_reporte_manual']), ('2026-11', False))

    def test_mes_invalido(self):
        r = self.client.post('/api/v1/facturacion/facturas/', {**self.base, 'mes_reporte': '2026-13'}, format='json')
        self.assertEqual(r.status_code, 400)


class ImportarFlotaTest(APITestCase):
    def test_mantenimiento_externo_con_factura_se_importa_una_sola_vez(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.flota.models import MovimientoVehiculo, Vehiculo
        from apps.proveedores.models import Proveedor
        user = crear_usuario('minerva_flota', 'superadmin')
        v = Vehiculo.objects.create(nombre='Sierra', tipo='camioneta', marca='GMC', modelo='x', color='r', kilometraje_actual=1)
        taller = Proveedor.objects.create(nombre='Taller Norte', tipo='servicio', created_by=user)
        mov = MovimientoVehiculo.objects.create(
            vehiculo=v, fecha='2026-11-10', concepto='Clutch', solicitado_por='x', motivo='y', registrado_por=user,
            tipo_mantenimiento='externo', costo=1500, proveedor=taller, factura=SimpleUploadedFile('f.pdf', b'%PDF-1.4'))
        MovimientoVehiculo.objects.create(  # sin factura: no aparece
            vehiculo=v, fecha='2026-11-11', concepto='Frenos', solicitado_por='x', motivo='y', registrado_por=user,
            tipo_mantenimiento='externo', costo=900, proveedor=taller)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')
        lista = self.client.get('/api/v1/facturacion/importar/?modulo=flota')
        self.assertEqual([i['id'] for i in lista.data], [mov.id])
        r = self.client.post('/api/v1/facturacion/importar/', {'modulo': 'flota', 'ids': [mov.id]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data[0]['modulo_origen'], r.data[0]['importe'], r.data[0]['concepto']), ('flota', '1500.00', 'Taller Norte'))
        self.assertTrue(r.data[0]['archivo'])
        self.client.post('/api/v1/facturacion/importar/', {'modulo': 'flota', 'ids': [mov.id]}, format='json')
        self.assertEqual(Factura.objects.filter(modulo_origen='flota').count(), 1)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class DuplicadosTest(APITestCase):
    def setUp(self):
        self.minerva = crear_usuario('minerva_dup', 'superadmin')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(self.minerva)}')

    def _subir(self, numero='A-1', importe='500.00', contenido=b'foto-uno', concepto='Ferretería', **extra):
        return self.client.post('/api/v1/facturacion/facturas/', {
            'numero_factura': numero, 'fecha': '2026-05-10', 'concepto': concepto, 'importe': importe,
            'archivo': SimpleUploadedFile('f.pdf', contenido), **extra,
        }, format='multipart')

    def test_mismo_archivo_se_bloquea_aun_con_motivo(self):
        self.assertEqual(self._subir().status_code, 201)
        r = self._subir(numero='B-2', motivo_no_duplicado='insisto')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['nivel'], 'bloqueo')
        self.assertEqual(Factura.objects.count(), 1)

    def test_importe_parecido_avisa_y_pasa_con_motivo(self):
        self._subir()
        r = self._subir(numero='B-2', contenido=b'otra')
        self.assertEqual((r.status_code, r.data['nivel']), (409, 'aviso'))
        r = self._subir(numero='B-2', contenido=b'otra', motivo_no_duplicado='Segunda carga del día')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client.get('/api/v1/facturacion/duplicados/').data, [])

    def _mantenimiento(self, contenido):
        from apps.flota.models import MovimientoVehiculo, Vehiculo

        return MovimientoVehiculo.objects.create(
            vehiculo=Vehiculo.objects.create(nombre='Ranger dup', kilometraje_actual=0), registrado_por=self.minerva,
            tipo_mantenimiento='externo', solicitado_por='x',
            concepto='Taller', motivo='x', costo='500.00', fecha='2026-05-11',
            factura=SimpleUploadedFile('t.pdf', contenido),
        )

    def test_importacion_detecta_y_vincula(self):
        factura_id = self._subir().data['id']
        mov = self._mantenimiento(b'foto-uno')
        url = '/api/v1/facturacion/importar/'
        item = self.client.get(url, {'modulo': 'flota'}).data[0]
        self.assertEqual(item['posibles_duplicados'][0]['id'], factura_id)
        self.assertEqual(self.client.post(url, {'modulo': 'flota', 'ids': [mov.id]}, format='json').status_code, 409)
        r = self.client.post('/api/v1/facturacion/vincular/',
                             {'factura': factura_id, 'modulo': 'flota', 'referencia_id': mov.id}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(self.client.get(url, {'modulo': 'flota'}).data[0]['ya_importada'])
        self.assertEqual(self.client.post(url, {'modulo': 'flota', 'ids': [mov.id]}, format='json').data, [])
        self.assertEqual(Factura.objects.count(), 1)

    def test_relacion_advierte_y_unificar_conserva_la_referencia(self):
        uno = self._subir().data['id']
        dos = Factura.objects.create(
            numero_factura='INV-9', fecha=date(2026, 5, 11), concepto='Ferretería', importe='500.00',
            modulo_origen='inventario', referencia_id=9, registrado_por=self.minerva,
        )
        url = '/api/v1/facturacion/relaciones/generar/'
        self.assertEqual(self.client.post(url, {'mes': '2026-05'}, format='json').status_code, 409)
        self.assertEqual(self.client.post(url, {'mes': '2026-05', 'confirmar': True}, format='json').status_code, 201)
        r = self.client.post('/api/v1/facturacion/duplicados/',
                             {'conservar': uno, 'otra': dos.id, 'accion': 'unificar'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Factura.objects.count(), 1)
        self.assertEqual(factura_de('inventario', 9).id, uno)
