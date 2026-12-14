import datetime
import json
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.flota.models import Vehiculo
from apps.hidraulica.models import Generador
from apps.users.models import User

from .clasificacion_abc import calcular_clasificacion_abc
from .models import (
    CategoriaInventario,
    Compra,
    EnvioMaterial,
    GrupoMaterial,
    ItemSolicitud,
    MovimientoInventario,
    PersonaReserva,
    Producto,
    RecepcionMaterial,
    RelacionCompras,
    ReporteFaltanteDanio,
    SolicitudMaterial,
    Ubicacion,
)

TOTAL_PRODUCTOS_PRECARGADOS = 121


def token(user):
    return str(RefreshToken.for_user(user).access_token)


def crear_usuario(username, rol):
    return User.objects.create_user(username=username, password='rsm12345', rol=rol)


def crear_producto(codigo='SM-TEST-001', stock_actual=10, stock_minimo=5, ubicacion=None):
    categoria = CategoriaInventario.objects.get(nombre='Herramientas')
    ubicacion = ubicacion or Ubicacion.objects.get(nombre='almacen')
    return Producto.objects.create(
        codigo=codigo,
        descripcion='Producto de prueba',
        categoria=categoria,
        ubicacion=ubicacion,
        stock_actual=stock_actual,
        stock_minimo=stock_minimo,
    )


def crear_movimiento_salida(producto, responsable, fecha=None, validado=True, rechazado=False):
    return MovimientoInventario.objects.create(
        producto=producto,
        tipo=MovimientoInventario.Tipo.SALIDA,
        cantidad='1.00',
        stock_anterior=producto.stock_actual,
        stock_resultante=producto.stock_actual,
        responsable=responsable,
        fecha_movimiento=fecha or timezone.localdate(),
        validado=validado,
        rechazado=rechazado,
    )


class ProductosPrecargadosTest(TestCase):
    def test_productos_precargados_existen(self):
        self.assertEqual(Producto.objects.count(), TOTAL_PRODUCTOS_PRECARGADOS)


class InventarioAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_test', 'campo')
        self.inventario = crear_usuario('yajaira_test', 'inventario')
        self.operaciones = crear_usuario('erik_test', 'operaciones')
        self.admin = crear_usuario('abigail_test', 'administrador')
        self.superadmin = crear_usuario('alberto_test', 'superadmin')
        self.producto = crear_producto()

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _movimiento_data(self, tipo='salida', cantidad='2.00'):
        return {'producto': self.producto.id, 'tipo': tipo, 'cantidad': cantidad, 'uso_descripcion': 'Prueba'}

    def test_salida_reduce_stock(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 8)
        self.assertEqual(resp.data['stock_anterior'], '10.00')
        self.assertEqual(resp.data['stock_resultante'], '8.00')

    def test_entrada_por_movimiento_ya_no_se_permite(self):
        # Las entradas solo se registran a través de una solicitud de material en Adquisiciones
        # (ver DarEntradaRecepcionView) — ningún rol puede crear una 'entrada' desde +Movimiento.
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='entrada', cantidad='5.00'), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 10)

    def test_inventario_registra_entrada_rapida(self):
        # Alta rápida: Yajaira ya tiene el material en la mano y solo necesita que suba el
        # stock, sin pasar por Adquisiciones (sin solicitud, sin factura, sin proveedor).
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/entrada-rapida/',
            {'producto': self.producto.id, 'cantidad': '5.00'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['tipo'], 'entrada')
        self.assertTrue(resp.data['validado'])
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 15)

    def test_entrada_rapida_ignora_ubicacion_distinta(self):
        otra_ubicacion = Ubicacion.objects.exclude(pk=self.producto.ubicacion_id).first()
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/entrada-rapida/',
            {'producto': self.producto.id, 'cantidad': '5.00', 'ubicacion': otra_ubicacion.id},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        ubicacion_original = self.producto.ubicacion_id
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.ubicacion_id, ubicacion_original)

    def test_campo_no_puede_registrar_entrada_rapida(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/entrada-rapida/',
            {'producto': self.producto.id, 'cantidad': '5.00'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 10)

    def test_stock_no_puede_ser_negativo(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='999.00'), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 10)

    def test_alerta_stock_minimo_se_genera(self):
        # stock_actual=10, stock_minimo=5 -> una salida de 6 deja el stock en 4 (<= minimo), dispara la alerta.
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='6.00'), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.producto.refresh_from_db()
        self.assertTrue(self.producto.en_stock_bajo)

    def test_yajaira_puede_cancelar_salida(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='3.00'), format='json',
        )
        movimiento_id = resp.data['id']
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 7)

        self._auth(self.inventario)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cancelar/',
            {'nota': 'Se capturó el producto equivocado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['rechazado'])
        self.assertEqual(resp.data['validado_por'], self.inventario.id)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 10)

    def test_campo_no_puede_cancelar_salida(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='3.00'), format='json',
        )
        movimiento_id = resp.data['id']

        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cancelar/', {'nota': 'Error mío'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_no_puede_cancelar_salida(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='3.00'), format='json',
        )
        movimiento_id = resp.data['id']

        self._auth(self.admin)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cancelar/', {'nota': 'Error'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cancelar_requiere_nota(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='3.00'), format='json',
        )
        movimiento_id = resp.data['id']

        self._auth(self.inventario)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cancelar/', {}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_se_puede_cancelar_salida_dos_veces(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='3.00'), format='json',
        )
        movimiento_id = resp.data['id']

        self._auth(self.inventario)
        url = f'/api/v1/inventario/movimientos/{movimiento_id}/cancelar/'
        resp = self.client.patch(url, {'nota': 'Error'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        resp = self.client.patch(url, {'nota': 'Otra vez'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_se_puede_cancelar_una_entrada(self):
        # Las entradas (siempre vía Adquisiciones) no pasan por este flujo de cancelación.
        entrada = MovimientoInventario.objects.create(
            producto=self.producto,
            tipo=MovimientoInventario.Tipo.ENTRADA,
            cantidad=5,
            stock_anterior=10,
            stock_resultante=15,
            responsable=self.inventario,
            validado=True,
            validado_por=self.inventario,
        )

        self._auth(self.inventario)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{entrada.id}/cancelar/', {'nota': 'Error'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_yajaira_puede_agregar_observaciones_sin_afectar_stock(self):
        # PATCH directo a /movimientos/{id}/ para agregar una nota — no debe revalidar el
        # stock (que puede haber bajado por movimientos posteriores) porque no se toca 'cantidad'.
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='9.00'), format='json',
        )
        movimiento_id = resp.data['id']
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 1)

        self._auth(self.inventario)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/', {'notas': 'Revisado, todo en orden'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data['notas'], 'Revisado, todo en orden')

    def test_campo_puede_registrar_salida(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida'), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_campo_no_puede_registrar_entrada(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='entrada'), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_operaciones_no_puede_registrar_movimiento(self):
        self._auth(self.operaciones)
        resp = self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida'), format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_campo_solo_ve_sus_movimientos(self):
        self._auth(self.campo)
        self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida'), format='json')

        self._auth(self.inventario)
        self.client.post(
            '/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida', cantidad='1.00'), format='json',
        )

        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/movimientos/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['responsable'], self.campo.id)

    def test_inventario_ve_todos_los_movimientos(self):
        self._auth(self.campo)
        self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida'), format='json')

        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/movimientos/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)

    def test_filtro_por_ubicacion(self):
        otra_ubicacion = Ubicacion.objects.get(nombre='hangar')
        otro_producto = crear_producto(codigo='SM-UBIC-001', ubicacion=otra_ubicacion)

        self._auth(self.campo)
        self.client.post('/api/v1/inventario/movimientos/', self._movimiento_data(tipo='salida'), format='json')
        self.client.post(
            '/api/v1/inventario/movimientos/',
            {'producto': otro_producto.id, 'tipo': 'salida', 'cantidad': '1.00', 'uso_descripcion': 'Prueba'},
            format='json',
        )

        self._auth(self.inventario)
        resp = self.client.get(f'/api/v1/inventario/movimientos/?ubicacion={otra_ubicacion.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['producto'], otro_producto.id)

    def test_alertas_stock_lista_productos_en_minimo(self):
        producto_bajo = crear_producto(codigo='SM-TEST-BAJO', stock_actual=3, stock_minimo=5)

        self._auth(self.operaciones)
        resp = self.client.get('/api/v1/inventario/alertas-stock/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        codigos = [p['codigo'] for p in resp.data]
        self.assertIn(producto_bajo.codigo, codigos)
        self.assertNotIn(self.producto.codigo, codigos)

    def test_campo_no_ve_alertas_stock(self):
        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/alertas-stock/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_inventario_crea_producto(self):
        self._auth(self.inventario)
        categoria = CategoriaInventario.objects.first()
        ubicacion = Ubicacion.objects.get(nombre='alacena')
        resp = self.client.post('/api/v1/inventario/productos/', {
            'codigo': 'AL-001',
            'descripcion': 'Producto nuevo',
            'categoria': categoria.id,
            'ubicacion': ubicacion.id,
            'unidad_medida': 'pieza',
            'stock_minimo': '10.00',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_codigo_debe_llevar_prefijo_de_la_ubicacion(self):
        self._auth(self.inventario)
        categoria = CategoriaInventario.objects.first()
        ubicacion = Ubicacion.objects.get(nombre='hangar')
        resp = self.client.post('/api/v1/inventario/productos/', {
            'codigo': 'AL-001', 'descripcion': 'X', 'categoria': categoria.id, 'ubicacion': ubicacion.id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('codigo', resp.data)

    def test_producto_no_puede_cambiar_de_ubicacion(self):
        self._auth(self.inventario)
        otra = Ubicacion.objects.exclude(pk=self.producto.ubicacion_id).first()
        resp = self.client.patch(
            f'/api/v1/inventario/productos/{self.producto.id}/', {'ubicacion': otra.id}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_no_puede_crear_producto(self):
        self._auth(self.campo)
        categoria = CategoriaInventario.objects.first()
        ubicacion = Ubicacion.objects.first()
        resp = self.client.post('/api/v1/inventario/productos/', {
            'codigo': 'SM-NUEVO-002',
            'descripcion': 'Producto nuevo',
            'categoria': categoria.id,
            'ubicacion': ubicacion.id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_inventario_elimina_producto(self):
        producto = crear_producto(codigo='SM-BORRAR-001')
        self._auth(self.inventario)
        resp = self.client.delete(f'/api/v1/inventario/productos/{producto.id}/')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        producto.refresh_from_db()
        self.assertFalse(producto.activo)

        resp = self.client.get('/api/v1/inventario/productos/', {'activo': 'true'})
        self.assertNotIn(producto.codigo, [p['codigo'] for p in resp.data])

    def test_codigo_repetido_indica_ubicacion_del_material_activo(self):
        existente = crear_producto(codigo='SM-DUP-001')
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/productos/', {
            'codigo': 'SM-DUP-001', 'descripcion': 'Otro', 'categoria': existente.categoria_id,
            'ubicacion': existente.ubicacion_id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('activo en', resp.data['codigo'][0])
        self.assertEqual(resp.data['producto_existente'], {'id': existente.id, 'activo': True})

    def test_codigo_repetido_de_producto_dado_de_baja_permite_reactivar(self):
        existente = crear_producto(codigo='SM-DUP-002')
        self._auth(self.inventario)
        self.client.delete(f'/api/v1/inventario/productos/{existente.id}/')
        resp = self.client.post('/api/v1/inventario/productos/', {
            'codigo': 'SM-DUP-002', 'descripcion': 'Otro', 'categoria': existente.categoria_id,
            'ubicacion': existente.ubicacion_id,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('dado de baja', resp.data['codigo'][0])
        self.assertEqual(resp.data['producto_existente'], {'id': existente.id, 'activo': False})

        resp = self.client.post(f'/api/v1/inventario/productos/{existente.id}/reactivar/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        existente.refresh_from_db()
        self.assertTrue(existente.activo)

    def test_campo_no_puede_reactivar_producto(self):
        existente = crear_producto(codigo='SM-DUP-003')
        existente.activo = False
        existente.save()
        self._auth(self.campo)
        resp = self.client.post(f'/api/v1/inventario/productos/{existente.id}/reactivar/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_campo_no_puede_eliminar_producto(self):
        producto = crear_producto(codigo='SM-BORRAR-002')
        self._auth(self.campo)
        resp = self.client.delete(f'/api/v1/inventario/productos/{producto.id}/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_resumen_inventario(self):
        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/resumen/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('total_productos', resp.data)
        self.assertIn('alertas_stock', resp.data)

    def test_reporte_diario_requiere_permiso(self):
        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/reporte-diario/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_reporte_diario_genera_pdf(self):
        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/reporte-diario/', {'fecha': '2026-08-26'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertIn('reporte_inventario_2026-08-26.pdf', resp['Content-Disposition'])
        self.assertTrue(resp.content.startswith(b'%PDF'))

    def test_lista_compras_requiere_permiso(self):
        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/lista-compras/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_lista_compras_genera_pdf(self):
        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/lista-compras/', {'desde': '2026-11-01', 'hasta': '2026-11-15'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertTrue(resp.content.startswith(b'%PDF'))

    def test_lista_compras_rechaza_rango_invertido(self):
        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/lista-compras/', {'desde': '2026-11-15', 'hasta': '2026-11-01'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_calculo_lista_compras_alacena(self):
        from datetime import date

        from .reportes import calcular_lista_compras

        alacena = Ubicacion.objects.get(nombre='alacena')
        leche = crear_producto('AL-T01', stock_actual=9, stock_minimo=10, ubicacion=alacena)
        crear_producto('AL-T02', stock_actual=10, stock_minimo=10, ubicacion=alacena)  # completo: no sale
        crear_producto('ALM-T01', stock_actual=0, stock_minimo=5, ubicacion=Ubicacion.objects.get(nombre='almacen'))  # otra ubicación: no sale
        # Salida posterior al corte: al 10/11 la existencia era 12, no 9.
        MovimientoInventario.objects.create(
            producto=leche, tipo='salida', cantidad='3.00', stock_anterior=12, stock_resultante=9,
            responsable=self.inventario, fecha_movimiento=date(2026, 11, 12),
        )
        filas = calcular_lista_compras(date(2026, 11, 1), date(2026, 11, 10))
        self.assertEqual(filas, [])  # al 10/11 había 12 >= 10
        filas = calcular_lista_compras(date(2026, 11, 1), date(2026, 11, 12))
        self.assertEqual([f['codigo'] for f in filas], ['AL-T01'])
        self.assertEqual(filas[0]['comprar'], 1)
        self.assertEqual(filas[0]['consumo'], 3)

    def test_historial_existencias_y_rango(self):
        from datetime import date

        alacena = Ubicacion.objects.get(nombre='alacena')
        leche = crear_producto('AL-H01', stock_actual=7, ubicacion=alacena)
        crear_producto('ALM-H01', stock_actual=4, ubicacion=Ubicacion.objects.get(nombre='almacen'))
        for dia, antes, despues in ((3, 12, 9), (12, 9, 7)):
            MovimientoInventario.objects.create(
                producto=leche, tipo='salida', cantidad=antes - despues, stock_anterior=antes,
                stock_resultante=despues, responsable=self.inventario, fecha_movimiento=date(2026, 11, dia),
                uso_descripcion='Desayuno <personal> & visitas',
            )
        self._auth(self.inventario)
        params = {'hasta': '2026-11-05', 'ubicacion': alacena.id}
        resp = self.client.get('/api/v1/inventario/historial/existencias/', params)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        filas = {f['codigo']: f['existencia'] for f in resp.data}
        self.assertEqual(filas['AL-H01'], 9)
        self.assertNotIn('ALM-H01', filas)

        resp = self.client.get('/api/v1/inventario/movimientos/', {'desde': '2026-11-01', 'hasta': '2026-11-05'})
        self.assertEqual([m['fecha_movimiento'] for m in resp.data], ['2026-11-03'])

        for secciones in ('', 'existencias', 'entrada,salida'):
            resp = self.client.get('/api/v1/inventario/historial/pdf/', {
                'desde': '2026-11-01', 'hasta': '2026-11-15', 'ubicacion': alacena.id, 'secciones': secciones,
            })
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertTrue(resp.content.startswith(b'%PDF'))

    def test_historial_valida_parametros_y_permiso(self):
        self._auth(self.inventario)
        for url, params in (
            ('historial/pdf/', {'desde': '2026-11-15', 'hasta': '2026-11-01'}),
            ('historial/pdf/', {'secciones': 'otra'}),
            ('historial/pdf/', {'ubicacion': 'abc'}),
            ('historial/existencias/', {'hasta': '2026-02-30'}),
            ('movimientos/', {'desde': 'ayer'}),
        ):
            resp = self.client.get(f'/api/v1/inventario/{url}', params)
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, (url, params))
        self._auth(self.campo)
        for url in ('historial/pdf/', 'historial/existencias/'):
            resp = self.client.get(f'/api/v1/inventario/{url}')
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_todos_los_roles_ven_productos(self):
        for user in (self.campo, self.inventario, self.operaciones, self.admin, self.superadmin):
            self._auth(user)
            resp = self.client.get('/api/v1/inventario/productos/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK)


def _fake_foto(nombre='evidencia.jpg'):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(nombre, b'contenido-fake-de-imagen', content_type='image/jpeg')


def _fake_audio(nombre='nota.webm'):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(nombre, b'contenido-fake-de-audio', content_type='audio/webm')


def _imagen_valida(nombre='factura.png'):
    """A diferencia de _fake_foto, produce bytes de imagen real — necesario para campos
    ImageField validados por el serializer (PIL revisa el contenido), no solo por el modelo."""
    import base64

    from django.core.files.uploadedfile import SimpleUploadedFile

    contenido = base64.b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
    )
    return SimpleUploadedFile(nombre, contenido, content_type='image/png')


class AdquisicionesAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_adq', 'campo')
        self.inventario = crear_usuario('yajaira_adq', 'inventario')
        self.operaciones = crear_usuario('erik_adq', 'operaciones')
        self.admin = crear_usuario('abigail_adq', 'administrador')
        self.superadmin = crear_usuario('alberto_adq', 'superadmin')
        self.producto = crear_producto(codigo='SM-ADQ-001', stock_actual=10, stock_minimo=5)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_solicitud(self, user, estado='enviada', cantidad='5.00'):
        self._auth(user)
        payload = {
            'area': 'campo',
            'descripcion_necesidad': 'Material para bebederos',
            'estado': estado,
            'items': [
                {'producto': self.producto.id, 'cantidad_solicitada': cantidad, 'unidad': 'pieza'},
            ],
        }
        resp = self.client.post('/api/v1/inventario/solicitudes/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data

    def _enviar(self, solicitud_id, item_id, enviador, cantidad='5.00'):
        self._auth(enviador)
        data = {
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_enviada': cantidad}]),
            'vehiculo': 'Sierra',
            'notas_envio': 'Salida de bodega',
            'fotos': [_fake_foto()],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud_id}/enviar/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data

    def test_folio_autogenerado_unico(self):
        s1 = self._crear_solicitud(self.campo)
        s2 = self._crear_solicitud(self.campo)
        self.assertTrue(s1['folio'].startswith('SM-'))
        self.assertNotEqual(s1['folio'], s2['folio'])

    def test_filtro_estado_acepta_lista_separada_por_comas(self):
        # La pantalla de recepción de Campo necesita ver 'enviada_rancho' y 'recibida_parcial'
        # a la vez, así que el filtro ?estado= acepta varios valores separados por coma.
        s1 = self._crear_solicitud(self.campo)  # queda en 'autorizada'
        s2 = self._crear_solicitud(self.campo)
        item2_id = s2['items'][0]['id']
        self._enviar(s2['id'], item2_id, self.operaciones)  # pasa a 'enviada_rancho'

        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/solicitudes/?estado=autorizada,enviada_rancho')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids = {s['id'] for s in resp.data}
        self.assertIn(s1['id'], ids)
        self.assertIn(s2['id'], ids)

        resp = self.client.get('/api/v1/inventario/solicitudes/?estado=enviada_rancho')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids = {s['id'] for s in resp.data}
        self.assertNotIn(s1['id'], ids)
        self.assertIn(s2['id'], ids)

    def test_solicitud_enviada_queda_lista_para_compra_sin_autorizacion_manual(self):
        # Las solicitudes de material ya no pasan por autorización manual: la coordinación es
        # comunicación directa entre solicitante y quien captura, así que quedan listas para
        # compra de inmediato (el endpoint /autorizar/ queda solo para solicitudes legacy).
        solicitud = self._crear_solicitud(self.campo)
        self.assertEqual(solicitud['estado'], 'autorizada')
        self.assertIsNone(solicitud['autorizado_por'])

        self._auth(self.admin)
        resp = self.client.post(f'/api/v1/inventario/solicitudes/{solicitud["id"]}/autorizar/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recibido_por_distinto_enviado_por(self):
        # se usa administrador como enviador porque es el único rol que puede enviar Y recibir,
        # para aislar la regla de "distinto usuario" de la regla de permisos por rol.
        solicitud = self._crear_solicitud(self.campo)
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.admin)

        # el mismo que envió intenta recibir -> rechazado
        self._auth(self.admin)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': '5.00', 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        # un usuario distinto sí puede recibir
        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

    def _crear_recepcion_completa(self, cantidad='5.00'):
        """Crea solicitud → envío → recepción completa. Ya NO mueve stock — eso lo hace
        DarEntradaRecepcionView cuando Yajaira lo confirma."""
        solicitud = self._crear_solicitud(self.campo, cantidad=cantidad)
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.operaciones, cantidad=cantidad)

        self._auth(self.campo)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': cantidad, 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return solicitud, resp.data

    def test_recepcion_no_mueve_stock_todavia(self):
        stock_antes = self.producto.stock_actual
        solicitud, _ = self._crear_recepcion_completa(cantidad='5.00')

        solicitud_db = SolicitudMaterial.objects.get(pk=solicitud['id'])
        self.assertEqual(solicitud_db.estado, SolicitudMaterial.Estado.RECIBIDA_COMPLETA)

        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, stock_antes)
        self.assertFalse(
            MovimientoInventario.objects.filter(producto=self.producto, tipo=MovimientoInventario.Tipo.ENTRADA).exists()
        )

    def test_dar_entrada_genera_movimiento_ligado_a_la_solicitud(self):
        stock_antes = self.producto.stock_actual
        solicitud, recepcion = self._crear_recepcion_completa(cantidad='5.00')

        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data['entrada_confirmada'])
        self.assertEqual(resp.data['entrada_confirmada_por'], self.inventario.id)

        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, stock_antes + 5)

        movimiento = MovimientoInventario.objects.filter(
            producto=self.producto, tipo=MovimientoInventario.Tipo.ENTRADA,
        ).latest('fecha_hora_registro')
        self.assertEqual(movimiento.cantidad, 5)
        self.assertEqual(movimiento.solicitud_id, solicitud['id'])
        self.assertTrue(movimiento.validado)
        self.assertEqual(movimiento.validado_por_id, self.inventario.id)

    def test_dar_entrada_no_cambia_la_ubicacion_de_un_producto_existente(self):
        # No hay traslados: cada producto conserva su ubicación (y su serie de códigos).
        otra_ubicacion = Ubicacion.objects.exclude(pk=self.producto.ubicacion_id).first()
        solicitud, recepcion = self._crear_recepcion_completa(cantidad='5.00')
        item_recepcion_id = recepcion['items'][0]['id']

        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {'ubicaciones': {item_recepcion_id: otra_ubicacion.id}}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        ubicacion_original = self.producto.ubicacion_id
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.ubicacion_id, ubicacion_original)

    def test_dar_entrada_dos_veces_falla(self):
        solicitud, recepcion = self._crear_recepcion_completa(cantidad='5.00')

        self._auth(self.inventario)
        url = f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/'
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_no_puede_dar_entrada(self):
        solicitud, recepcion = self._crear_recepcion_completa(cantidad='5.00')

        self._auth(self.campo)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def _crear_recepcion_producto_nuevo(self, cantidad='3.00'):
        """Igual que _crear_recepcion_completa pero el ítem solicitado no existe en catálogo
        (es_producto_nuevo, sin producto FK) — así se ejercita el alta en 'dar entrada'."""
        self._auth(self.campo)
        payload = {
            'area': 'campo',
            'descripcion_necesidad': 'Material nuevo para bebederos',
            'estado': 'enviada',
            'items': [
                {
                    'descripcion_libre': 'Manguera de 1 pulgada',
                    'cantidad_solicitada': cantidad,
                    'unidad': 'rollo',
                    'es_producto_nuevo': True,
                },
            ],
        }
        resp = self.client.post('/api/v1/inventario/solicitudes/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        solicitud = resp.data
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.operaciones, cantidad=cantidad)

        self._auth(self.campo)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': cantidad, 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return solicitud, resp.data

    def test_dar_entrada_sin_datos_de_producto_nuevo_no_aplica_nada(self):
        # Antes de este fix, un ítem 'producto nuevo' se saltaba en silencio y el material se
        # perdía (la recepción quedaba marcada como entrada confirmada sin subir stock). Ahora
        # debe rechazarse con 400 y no tocar nada, en vez de aplicar los demás ítems a medias.
        solicitud, recepcion = self._crear_recepcion_producto_nuevo(cantidad='3.00')

        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(resp.data['productos_nuevos_pendientes']), 1)

        recepcion_db = RecepcionMaterial.objects.get(pk=recepcion['id'])
        self.assertFalse(recepcion_db.entrada_confirmada)
        self.assertFalse(Producto.objects.filter(codigo='ALM-001').exists())

    def test_dar_entrada_con_datos_da_de_alta_el_producto_y_sube_stock(self):
        solicitud, recepcion = self._crear_recepcion_producto_nuevo(cantidad='3.00')
        item_recepcion_id = recepcion['items'][0]['id']
        categoria = CategoriaInventario.objects.first()
        ubicacion = Ubicacion.objects.get(nombre='almacen')

        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {
                'ubicaciones': {item_recepcion_id: ubicacion.id},
                'productos_nuevos': {item_recepcion_id: {'codigo': 'ALM-001', 'categoria': categoria.id}},
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data['entrada_confirmada'])

        producto = Producto.objects.get(codigo='ALM-001')
        self.assertEqual(producto.descripcion, 'Manguera de 1 pulgada')
        self.assertEqual(producto.categoria_id, categoria.id)
        self.assertEqual(producto.ubicacion_id, ubicacion.id)
        self.assertEqual(producto.stock_actual, Decimal('3.00'))

        item_solicitud = ItemSolicitud.objects.get(pk=solicitud['items'][0]['id'])
        self.assertEqual(item_solicitud.producto_id, producto.id)

        movimiento = MovimientoInventario.objects.get(producto=producto, tipo=MovimientoInventario.Tipo.ENTRADA)
        self.assertEqual(movimiento.cantidad, Decimal('3.00'))
        self.assertEqual(movimiento.stock_anterior, 0)

    def test_dar_entrada_producto_nuevo_con_codigo_repetido_falla(self):
        solicitud, recepcion = self._crear_recepcion_producto_nuevo(cantidad='3.00')
        item_recepcion_id = recepcion['items'][0]['id']
        categoria = CategoriaInventario.objects.first()
        ubicacion = Ubicacion.objects.first()

        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/{recepcion["id"]}/dar-entrada/',
            {
                'ubicaciones': {item_recepcion_id: ubicacion.id},
                'productos_nuevos': {
                    item_recepcion_id: {'codigo': self.producto.codigo, 'categoria': categoria.id},
                },
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recepcion_con_nota_de_voz_se_guarda(self):
        solicitud = self._crear_solicitud(self.campo, cantidad='5.00')
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.operaciones, cantidad='5.00')

        self._auth(self.campo)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': '5.00', 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
            'audio': _fake_audio(),
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertTrue(resp.data['audio'])

    def test_recepcion_con_audio_formato_invalido_falla(self):
        solicitud = self._crear_solicitud(self.campo, cantidad='5.00')
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.operaciones, cantidad='5.00')

        self._auth(self.campo)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': '5.00', 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
            'audio': _fake_audio('nota.exe'),
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('audio', resp.data)

    def test_reporte_faltante_genera_alerta(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/inventario/reportes-faltantes/', {
            'producto': self.producto.id,
            'descripcion': 'Llegaron 2 sacos rotos',
            'tipo': 'danio',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        reporte = ReporteFaltanteDanio.objects.get(pk=resp.data['id'])
        self.assertEqual(reporte.estado, ReporteFaltanteDanio.Estado.ABIERTO)

    def test_operaciones_no_puede_registrar_recepcion(self):
        solicitud = self._crear_solicitud(self.campo)
        item_id = solicitud['items'][0]['id']
        self._enviar(solicitud['id'], item_id, self.operaciones)

        self._auth(self.operaciones)
        data = {
            'estado_general': 'completo',
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_recibida': '5.00', 'estado_item': 'ok'}]),
            'fotos_llegada': [_fake_foto('llegada.jpg')],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/recepciones/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_campo_no_puede_registrar_envio(self):
        solicitud = self._crear_solicitud(self.campo)
        item_id = solicitud['items'][0]['id']

        self._auth(self.campo)
        data = {
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_enviada': '5.00'}]),
            'fotos': [_fake_foto()],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/enviar/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_comparativo_solo_visible_para_roles_completos(self):
        solicitud = self._crear_solicitud(self.campo)

        self._auth(self.campo)
        resp = self.client.get(f'/api/v1/inventario/solicitudes/{solicitud["id"]}/comparativo/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.inventario)
        resp = self.client.get(f'/api/v1/inventario/solicitudes/{solicitud["id"]}/comparativo/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


class ComprasYRelacionAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_compra', 'campo')
        self.inventario = crear_usuario('yajaira_compra', 'inventario')
        self.operaciones = crear_usuario('erik_compra', 'operaciones')
        self.admin = crear_usuario('abigail_compra', 'administrador')
        self.superadmin = crear_usuario('alberto_compra', 'superadmin')
        self.producto = crear_producto(codigo='SM-CMP-001', stock_actual=10, stock_minimo=5)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _crear_solicitud_autorizada(self, user=None):
        solicitante = user or self.campo
        self._auth(solicitante)
        payload = {
            'area': 'campo',
            'descripcion_necesidad': 'Material para bebederos',
            'estado': 'enviada',
            'items': [{'producto': self.producto.id, 'cantidad_solicitada': '5.00', 'unidad': 'pieza'}],
        }
        resp = self.client.post('/api/v1/inventario/solicitudes/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data

    def _registrar_compra(self, solicitud_id, registrador, comprador=None, monto='500.00', fecha=None):
        self._auth(registrador)
        data = {
            'comprado_por': (comprador or self.operaciones).id,
            'monto_total': monto,
            'foto_factura': _imagen_valida(),
        }
        if fecha:
            data['fecha_compra'] = fecha
        return self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud_id}/compra/', data, format='multipart',
        )

    def test_registrar_compra_cambia_estado_a_en_compra(self):
        solicitud = self._crear_solicitud_autorizada()
        resp = self._registrar_compra(solicitud['id'], self.inventario)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['comprado_por'], self.operaciones.id)

        solicitud_db = SolicitudMaterial.objects.get(pk=solicitud['id'])
        self.assertEqual(solicitud_db.estado, SolicitudMaterial.Estado.EN_COMPRA)

    def test_no_se_puede_registrar_compra_dos_veces(self):
        solicitud = self._crear_solicitud_autorizada()
        resp = self._registrar_compra(solicitud['id'], self.inventario)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

        resp = self._registrar_compra(solicitud['id'], self.inventario)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_no_puede_registrar_compra(self):
        solicitud = self._crear_solicitud_autorizada()
        resp = self._registrar_compra(solicitud['id'], self.campo)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def _actualizar_compra(self, solicitud_id, registrador, **overrides):
        self._auth(registrador)
        return self.client.patch(
            f'/api/v1/inventario/solicitudes/{solicitud_id}/compra/', overrides, format='multipart',
        )

    def test_editar_compra_corrige_monto_antes_de_enviar(self):
        solicitud = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud['id'], self.inventario, monto='500.00')

        resp = self._actualizar_compra(solicitud['id'], self.inventario, monto_total='650.00')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data['monto_total'], '650.00')

        compra = Compra.objects.get(solicitud_id=solicitud['id'])
        self.assertEqual(str(compra.monto_total), '650.00')

    def test_campo_no_puede_editar_compra(self):
        solicitud = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud['id'], self.inventario)

        resp = self._actualizar_compra(solicitud['id'], self.campo, monto_total='999.00')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_no_se_puede_editar_compra_sin_registrar(self):
        solicitud = self._crear_solicitud_autorizada()
        resp = self._actualizar_compra(solicitud['id'], self.inventario, monto_total='999.00')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_se_puede_editar_compra_despues_de_registrar_envio(self):
        solicitud = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud['id'], self.inventario)

        item_id = solicitud['items'][0]['id']
        self._auth(self.operaciones)
        data = {
            'items': json.dumps([{'item_solicitud': item_id, 'cantidad_enviada': '5.00'}]),
            'vehiculo': 'Sierra',
            'fotos': [_fake_foto()],
        }
        resp = self.client.post(
            f'/api/v1/inventario/solicitudes/{solicitud["id"]}/enviar/', data, format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

        resp = self._actualizar_compra(solicitud['id'], self.inventario, monto_total='999.00')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_se_puede_comprar_una_solicitud_en_borrador(self):
        self._auth(self.campo)
        payload = {
            'area': 'campo',
            'descripcion_necesidad': 'Material para bebederos',
            'estado': 'borrador',
            'items': [{'producto': self.producto.id, 'cantidad_solicitada': '5.00', 'unidad': 'pieza'}],
        }
        resp = self.client.post('/api/v1/inventario/solicitudes/', payload, format='json')
        solicitud = resp.data
        self.assertEqual(solicitud['estado'], 'borrador')

        resp = self._registrar_compra(solicitud['id'], self.inventario)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_relacion_compras_solo_incluye_compras_del_rango_sin_asignar(self):
        hoy = timezone.localdate()
        hace_10_dias = hoy - datetime.timedelta(days=10)

        solicitud_semana = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud_semana['id'], self.inventario, fecha=str(hoy))

        solicitud_vieja = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud_vieja['id'], self.inventario, fecha=str(hace_10_dias))

        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/relaciones-compras/', {
            'fecha_inicio': str(hoy - datetime.timedelta(days=3)),
            'fecha_fin': str(hoy),
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(len(resp.data['compras']), 1)
        self.assertEqual(resp.data['compras'][0]['solicitud'], solicitud_semana['id'])
        self.assertEqual(resp.data['estado'], 'borrador')

    def test_relacion_compras_sin_compras_en_rango_falla(self):
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/relaciones-compras/', {
            'fecha_inicio': '2020-01-01',
            'fecha_fin': '2020-01-07',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_administrador_no_puede_generar_relacion_pero_si_verla(self):
        solicitud = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud['id'], self.inventario)

        hoy = str(timezone.localdate())
        self._auth(self.admin)
        resp = self.client.post('/api/v1/inventario/relaciones-compras/', {
            'fecha_inicio': hoy, 'fecha_fin': hoy,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/relaciones-compras/', {
            'fecha_inicio': hoy, 'fecha_fin': hoy,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

        self._auth(self.admin)
        resp = self.client.get('/api/v1/inventario/relaciones-compras/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)

    def test_enviar_relacion_compras_marca_estado_y_no_se_puede_reenviar(self):
        solicitud = self._crear_solicitud_autorizada()
        self._registrar_compra(solicitud['id'], self.inventario)

        hoy = str(timezone.localdate())
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/relaciones-compras/', {
            'fecha_inicio': hoy, 'fecha_fin': hoy,
        }, format='json')
        relacion_id = resp.data['id']

        resp = self.client.post(f'/api/v1/inventario/relaciones-compras/{relacion_id}/enviar/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data['estado'], 'enviada')
        self.assertIsNotNone(RelacionCompras.objects.get(pk=relacion_id).enviada_en)

        resp = self.client.post(f'/api/v1/inventario/relaciones-compras/{relacion_id}/enviar/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class ClasificacionABCCalculoTest(TestCase):
    """Prueba la función de cálculo directamente, aislando el catálogo precargado
    (121 productos, ver migración 0003) con querysets explícitos por código."""

    def setUp(self):
        self.usuario = crear_usuario('yajaira_abc_calc_test', 'inventario')

    def test_score_y_clase_con_valores_conocidos(self):
        # Sin salidas registradas -> frecuencia normalizada = 0 para los 3, el score
        # depende solo de valor económico (40%) y criticidad (20%).
        p1 = crear_producto(codigo='SM-ABC-001', stock_actual=100, stock_minimo=0)
        p1.costo_unitario = Decimal('1000.00')
        p1.criticidad = Producto.Criticidad.ALTA
        p1.save()

        p2 = crear_producto(codigo='SM-ABC-002', stock_actual=10, stock_minimo=0)
        p2.costo_unitario = Decimal('100.00')
        p2.criticidad = Producto.Criticidad.MEDIA
        p2.save()

        p3 = crear_producto(codigo='SM-ABC-003', stock_actual=1, stock_minimo=0)
        p3.costo_unitario = Decimal('1.00')
        p3.criticidad = Producto.Criticidad.BAJA
        p3.save()

        qs = Producto.objects.filter(codigo__in=['SM-ABC-001', 'SM-ABC-002', 'SM-ABC-003'])
        resultado = calcular_clasificacion_abc(productos_qs=qs)
        self.assertEqual(len(resultado), 3)

        p1.refresh_from_db()
        p2.refresh_from_db()
        p3.refresh_from_db()

        # Cumulativo esperado: P1 78.5% (<=80 -> A), P1+P2 94.8% (<=95 -> B), total 100% (-> C)
        self.assertEqual(p1.clase_abc, 'A')
        self.assertEqual(p1.score_abc, Decimal('60.00'))
        self.assertEqual(p2.clase_abc, 'B')
        self.assertEqual(p2.score_abc, Decimal('12.40'))
        self.assertEqual(p3.clase_abc, 'C')
        self.assertEqual(p3.score_abc, Decimal('4.00'))
        self.assertIsNotNone(p1.clasificado_en)

    def test_catalogo_vacio_no_falla(self):
        resultado = calcular_clasificacion_abc(productos_qs=Producto.objects.none())
        self.assertEqual(resultado, [])

    def test_sin_variacion_de_valor_no_causa_division_por_cero(self):
        # Todo el catalogo (aislado) en costo_unitario=0 y stock_actual=0 -> maximo_valor
        # del catalogo es 0, y sin movimientos maximo_frecuencia tambien es 0.
        crear_producto(codigo='SM-ABC-010', stock_actual=0, stock_minimo=0)
        crear_producto(codigo='SM-ABC-011', stock_actual=0, stock_minimo=0)

        qs = Producto.objects.filter(codigo__in=['SM-ABC-010', 'SM-ABC-011'])
        resultado = calcular_clasificacion_abc(productos_qs=qs)

        self.assertEqual(len(resultado), 2)
        for producto in resultado:
            self.assertIn(producto.clase_abc, ['A', 'B', 'C'])
            self.assertIsNotNone(producto.score_abc)

    def test_frecuencia_solo_cuenta_salidas_validadas_no_rechazadas_ultimos_30_dias(self):
        p_dentro = crear_producto(codigo='SM-ABC-020', stock_actual=5, stock_minimo=0)
        p_fuera = crear_producto(codigo='SM-ABC-021', stock_actual=5, stock_minimo=0)
        hoy = timezone.localdate()

        for _ in range(5):
            crear_movimiento_salida(p_dentro, self.usuario, fecha=hoy)
        crear_movimiento_salida(p_dentro, self.usuario, fecha=hoy - datetime.timedelta(days=31))  # fuera de ventana
        crear_movimiento_salida(p_dentro, self.usuario, fecha=hoy, validado=False)  # no validada
        crear_movimiento_salida(p_dentro, self.usuario, fecha=hoy, rechazado=True)  # rechazada

        qs = Producto.objects.filter(codigo__in=['SM-ABC-020', 'SM-ABC-021'])
        calcular_clasificacion_abc(productos_qs=qs)

        p_dentro.refresh_from_db()
        p_fuera.refresh_from_db()
        self.assertGreater(p_dentro.score_abc, p_fuera.score_abc)


class ClasificacionABCAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_abc_api_test', 'campo')
        self.inventario = crear_usuario('yajaira_abc_api_test', 'inventario')
        self.operaciones = crear_usuario('erik_abc_api_test', 'operaciones')
        self.producto = crear_producto(codigo='SM-ABC-100')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_operaciones_puede_recalcular(self):
        self._auth(self.operaciones)
        resp = self.client.post('/api/v1/inventario/productos/clasificacion-abc/recalcular/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_campo_no_puede_recalcular(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/inventario/productos/clasificacion-abc/recalcular/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_recalculo_persiste_clase_score_y_fecha_sin_recalcular_en_cada_get(self):
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/productos/clasificacion-abc/recalcular/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.producto.refresh_from_db()
        self.assertIsNotNone(self.producto.clase_abc)
        self.assertIsNotNone(self.producto.score_abc)
        self.assertIsNotNone(self.producto.clasificado_en)

        resp = self.client.get(f'/api/v1/inventario/productos/{self.producto.id}/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['clase_abc'], self.producto.clase_abc)
        self.assertEqual(resp.data['score_abc'], str(self.producto.score_abc))

    def test_operaciones_puede_editar_costo_y_criticidad(self):
        self._auth(self.operaciones)
        resp = self.client.patch(
            f'/api/v1/inventario/productos/{self.producto.id}/',
            {'costo_unitario': '50.00', 'criticidad': 'alta'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.costo_unitario, Decimal('50.00'))
        self.assertEqual(self.producto.criticidad, 'alta')

    def test_operaciones_no_puede_editar_otros_campos_del_catalogo(self):
        self._auth(self.operaciones)
        resp = self.client.patch(
            f'/api/v1/inventario/productos/{self.producto.id}/',
            {'descripcion': 'Cambiado por operaciones'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_operaciones_no_puede_mezclar_campos_abc_con_catalogo_general(self):
        self._auth(self.operaciones)
        resp = self.client.patch(
            f'/api/v1/inventario/productos/{self.producto.id}/',
            {'costo_unitario': '50.00', 'descripcion': 'Cambiado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class GrupoMaterialAPITest(APITestCase):
    def setUp(self):
        self.inventario = crear_usuario('yajaira_grupo_test', 'inventario')
        self.campo = crear_usuario('chino_grupo_test', 'campo')
        self.ubicacion_a, self.ubicacion_b = Ubicacion.objects.all()[:2]
        self.p1 = crear_producto(codigo='SM-GRP-001', ubicacion=self.ubicacion_a)
        self.p2 = crear_producto(codigo='SM-GRP-002', ubicacion=self.ubicacion_a)
        self.p3 = crear_producto(codigo='SM-GRP-003', ubicacion=self.ubicacion_b)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_crear_grupo_con_misma_ubicacion(self):
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/grupos-material/',
            {'nombre': 'Tornillos y tuercas', 'producto_ids': [self.p1.id, self.p2.id]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['ubicacion'], self.ubicacion_a.id)
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.grupo_id, resp.data['id'])
        self.assertEqual(self.p2.grupo_id, resp.data['id'])

    def test_no_se_puede_agrupar_ubicaciones_distintas(self):
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/grupos-material/',
            {'nombre': 'Mezcla inválida', 'producto_ids': [self.p1.id, self.p3.id]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.p1.refresh_from_db()
        self.p3.refresh_from_db()
        self.assertIsNone(self.p1.grupo_id)
        self.assertIsNone(self.p3.grupo_id)

    def test_reasignar_producto_a_otro_grupo_lo_quita_del_anterior(self):
        self._auth(self.inventario)
        grupo1 = GrupoMaterial.objects.create(nombre='Grupo 1', ubicacion=self.ubicacion_a, creado_por=self.inventario)
        self.p1.grupo = grupo1
        self.p1.save(update_fields=['grupo'])

        resp = self.client.post(
            '/api/v1/inventario/grupos-material/',
            {'nombre': 'Grupo 2', 'producto_ids': [self.p1.id, self.p2.id]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.grupo_id, resp.data['id'])
        self.assertEqual(grupo1.productos.count(), 0)

    def test_editar_grupo_quitando_un_producto_lo_desagrupa(self):
        self._auth(self.inventario)
        grupo = GrupoMaterial.objects.create(nombre='Grupo', ubicacion=self.ubicacion_a, creado_por=self.inventario)
        Producto.objects.filter(pk__in=[self.p1.id, self.p2.id]).update(grupo=grupo)

        resp = self.client.patch(
            f'/api/v1/inventario/grupos-material/{grupo.id}/',
            {'nombre': 'Grupo renombrado', 'producto_ids': [self.p1.id]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.grupo_id, grupo.id)
        self.assertIsNone(self.p2.grupo_id)
        grupo.refresh_from_db()
        self.assertEqual(grupo.nombre, 'Grupo renombrado')

    def test_campo_no_puede_crear_grupo(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/grupos-material/',
            {'nombre': 'Intento de campo', 'producto_ids': [self.p1.id]},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_filtro_sin_grupo_oculta_productos_agrupados_y_el_grupo_cuenta_sus_productos(self):
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/grupos-material/', {
            'nombre': 'Freezer', 'producto_ids': [self.p1.id],
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['total_productos'], 1)
        resp = self.client.get('/api/v1/inventario/productos/', {'sin_grupo': 'true', 'activo': 'true'})
        ids = [p['id'] for p in resp.data]
        self.assertNotIn(self.p1.id, ids)
        self.assertIn(self.p2.id, ids)

    def test_filtrar_productos_por_grupo(self):
        grupo = GrupoMaterial.objects.create(nombre='Grupo', ubicacion=self.ubicacion_a, creado_por=self.inventario)
        self.p1.grupo = grupo
        self.p1.save(update_fields=['grupo'])

        self._auth(self.inventario)
        resp = self.client.get(f'/api/v1/inventario/productos/?grupo={grupo.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([p['id'] for p in resp.data], [self.p1.id])


class ResguardoAPITest(APITestCase):
    def setUp(self):
        self.campo = crear_usuario('chino_resguardo_test', 'campo')
        self.otro_campo = crear_usuario('beto_resguardo_test', 'campo')
        self.inventario = crear_usuario('yajaira_resguardo_test', 'inventario')
        self.producto = crear_producto(codigo='SM-RESG-001', stock_actual=20)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _salida_resguardo_data(self, **extra):
        data = {
            'producto': self.producto.id, 'tipo': 'salida', 'cantidad': '5.00',
            'en_resguardo': 'true', 'resguardo_lugar': 'Camioneta de Chilo',
        }
        data.update(extra)
        return data

    def test_salida_en_resguardo_requiere_lugar(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/',
            self._salida_resguardo_data(resguardo_lugar=''),
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_salida_en_resguardo_se_crea_correctamente(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertTrue(resp.data['en_resguardo'])
        self.assertEqual(resp.data['resguardo_lugar'], 'Camioneta de Chilo')
        self.assertFalse(resp.data['resguardo_cerrado'])
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 15)

    def test_cerrar_resguardo_usado_no_cambia_stock(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        movimiento_id = resp.data['id']

        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data['resguardo_cerrado'])
        self.assertEqual(resp.data['resguardo_resolucion'], 'usado')
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 15)

    def test_cerrar_resguardo_regresado_restaura_stock(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        movimiento_id = resp.data['id']

        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'regresado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 20)

    def test_campo_no_puede_cerrar_resguardo_de_otro(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        movimiento_id = resp.data['id']

        self._auth(self.otro_campo)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_inventario_puede_cerrar_resguardo_de_cualquiera(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        movimiento_id = resp.data['id']

        self._auth(self.inventario)
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

    def test_no_se_puede_cerrar_resguardo_dos_veces(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json',
        )
        movimiento_id = resp.data['id']
        self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'}, format='json',
        )
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_se_puede_cerrar_movimiento_que_no_es_resguardo(self):
        self._auth(self.campo)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/',
            {'producto': self.producto.id, 'tipo': 'salida', 'cantidad': '2.00'},
            format='json',
        )
        movimiento_id = resp.data['id']
        resp = self.client.patch(
            f'/api/v1/inventario/movimientos/{movimiento_id}/cerrar-resguardo/',
            {'resolucion': 'usado'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_filtro_en_resguardo_y_resguardo_cerrado(self):
        self._auth(self.campo)
        self.client.post('/api/v1/inventario/movimientos/', self._salida_resguardo_data(), format='json')
        self.client.post(
            '/api/v1/inventario/movimientos/',
            {'producto': self.producto.id, 'tipo': 'salida', 'cantidad': '1.00'},
            format='json',
        )

        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/movimientos/?en_resguardo=true&resguardo_cerrado=false')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)
        self.assertTrue(resp.data[0]['en_resguardo'])


class SalidaCombustibleAPITest(APITestCase):
    """Las salidas de gasolina/diésel necesitan un destino: un vehículo de la flota o un
    generador fijo (ej. Generador Azul) — ver MovimientoInventarioSerializer.validate."""

    def setUp(self):
        self.inventario = crear_usuario('yajaira_combustible', 'inventario')
        self.combustible = Producto.objects.create(
            codigo='SM-TEST-COMB',
            descripcion='Gasolina de prueba',
            categoria=CategoriaInventario.objects.get(nombre='Combustibles'),
            ubicacion=Ubicacion.objects.get(nombre='hangar'),
            stock_actual=100,
            unidad_medida='litro',
        )
        self.vehiculo = Vehiculo.objects.create(
            nombre='Camioneta de prueba', tipo='camioneta', marca='Ford', modelo='F150',
            color='Blanco', kilometraje_actual=0,
        )
        self.generador = Generador.objects.get(nombre=Generador.Nombre.AZUL)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _data(self, extra=None):
        data = {'producto': self.combustible.id, 'tipo': 'salida', 'cantidad': '5.00'}
        data.update(extra or {})
        return data

    def test_salida_combustible_sin_destino_falla(self):
        self._auth(self.inventario)
        resp = self.client.post('/api/v1/inventario/movimientos/', self._data(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_salida_combustible_con_vehiculo(self):
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._data({'vehiculo': self.vehiculo.id}), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['vehiculo_codigo'], self.vehiculo.nombre)

    def test_salida_combustible_con_generador(self):
        self._auth(self.inventario)
        resp = self.client.post(
            '/api/v1/inventario/movimientos/', self._data({'generador': self.generador.id}), format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['generador'], self.generador.id)
        self.assertEqual(resp.data['vehiculo_codigo'], 'Azul')

    def test_inventario_puede_listar_generadores(self):
        self._auth(self.inventario)
        resp = self.client.get('/api/v1/inventario/generadores/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(any(g['nombre'] == 'azul' for g in resp.data))


class AjustarStockAPITest(APITestCase):
    """Corrección manual de stock (conteo físico, merma) — a diferencia del PATCH normal del
    catálogo, exige motivo y deja un MovimientoInventario tipo 'ajuste' en el historial."""

    def setUp(self):
        self.inventario = crear_usuario('yajaira_ajuste', 'inventario')
        self.campo = crear_usuario('chino_ajuste', 'campo')
        self.producto = crear_producto(codigo='SM-TEST-AJUSTE', stock_actual=10)

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_inventario_ajusta_stock_con_motivo(self):
        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/productos/{self.producto.id}/ajustar-stock/',
            {'stock_nuevo': '7.00', 'motivo': 'Conteo físico'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock_actual, 7)
        self.assertEqual(resp.data['tipo'], 'ajuste')

    def test_ajuste_sin_motivo_falla(self):
        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/productos/{self.producto.id}/ajustar-stock/',
            {'stock_nuevo': '7.00', 'motivo': ''}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_ajuste_con_mismo_stock_falla(self):
        self._auth(self.inventario)
        resp = self.client.post(
            f'/api/v1/inventario/productos/{self.producto.id}/ajustar-stock/',
            {'stock_nuevo': '10.00', 'motivo': 'Sin cambios'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_no_puede_ajustar_stock(self):
        self._auth(self.campo)
        resp = self.client.post(
            f'/api/v1/inventario/productos/{self.producto.id}/ajustar-stock/',
            {'stock_nuevo': '7.00', 'motivo': 'Conteo'}, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class SiguienteCodigoAPITest(APITestCase):
    """Sugerencia del siguiente código al dar de alta un producto — ver
    SiguienteCodigoProductoView."""

    def setUp(self):
        self.inventario = crear_usuario('yajaira_codigo', 'inventario')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def test_sugiere_siguiente_codigo_de_la_ubicacion(self):
        hangar = Ubicacion.objects.get(nombre='hangar')
        alacena = Ubicacion.objects.get(nombre='alacena')
        Producto.objects.create(
            codigo='HNG-009', descripcion='Producto tope',
            categoria=CategoriaInventario.objects.first(), ubicacion=hangar,
        )
        self._auth(self.inventario)
        resp = self.client.get(f'/api/v1/inventario/productos/siguiente-codigo/?ubicacion={hangar.id}')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['siguiente_codigo'], 'HNG-010')
        # Cada ubicación lleva su propia serie.
        resp = self.client.get(f'/api/v1/inventario/productos/siguiente-codigo/?ubicacion={alacena.id}')
        self.assertEqual(resp.data['siguiente_codigo'], 'AL-001')


class SalidaAlimentosAPITest(APITestCase):
    """Salidas de comida del personal: piden tiempo de comida y quién la retiró."""

    def setUp(self):
        self.campo = crear_usuario('chino_comida', 'campo')
        self.inventario = crear_usuario('yajaira_comida', 'inventario')
        alacena = Ubicacion.objects.get(nombre='alacena')
        self.producto = crear_producto(codigo='AL-900', ubicacion=alacena)
        self.persona = PersonaReserva.objects.get(nombre='Beto')

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(user)}')

    def _salida(self, **extra):
        data = {'producto': self.producto.id, 'tipo': 'salida', 'cantidad': '1.00', **extra}
        return self.client.post('/api/v1/inventario/movimientos/', data, format='multipart')

    def test_personal_precargado(self):
        self.assertEqual(PersonaReserva.objects.filter(activo=True).count(), 4)

    def test_personal_dado_de_baja_no_aparece(self):
        self._auth(self.campo)
        resp = self.client.get('/api/v1/inventario/personal/')
        datos = resp.data['results'] if isinstance(resp.data, dict) else resp.data
        nombres = {p['nombre'] for p in datos}
        self.assertFalse(nombres & {'Cristo', 'JH', 'La Uva'})

    def test_salida_sin_datos_de_comida_falla(self):
        self._auth(self.campo)
        resp = self._salida()
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('tiempo_comida', resp.data)
        self.assertIn('retirado_por', resp.data)

    def test_salida_registra_comida_y_persona(self):
        self._auth(self.campo)
        resp = self._salida(tiempo_comida='cena', retirado_por=self.persona.id)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['uso_descripcion'], 'Cena')
        self.assertEqual(resp.data['retirado_por_detalle']['nombre'], 'Beto')

    def test_alta_de_personal_y_duplicado(self):
        self._auth(self.inventario)
        url = '/api/v1/inventario/personal/'
        self.assertEqual(self.client.post(url, {'nombre': 'Chuy'}).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.client.post(url, {'nombre': ' chuy '}).status_code, status.HTTP_400_BAD_REQUEST)

    def test_campo_no_puede_dar_de_alta_personal(self):
        self._auth(self.campo)
        resp = self.client.post('/api/v1/inventario/personal/', {'nombre': 'Otro'})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


class FechaMovimientoAPITest(APITestCase):
    """Solo Administración (administrador/superadmin) puede cambiar la fecha de una salida."""

    def setUp(self):
        self.producto = crear_producto(codigo='ALM-900')
        self.ayer = timezone.localdate() - datetime.timedelta(days=1)

    def _salida(self, rol, fecha):
        usuario = crear_usuario(f'{rol}_fecha', rol)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(usuario)}')
        return self.client.post('/api/v1/inventario/movimientos/', {
            'producto': self.producto.id, 'tipo': 'salida', 'cantidad': '1.00',
            'fecha_movimiento': fecha.isoformat(),
        }, format='multipart')

    def test_administrador_registra_con_fecha_anterior(self):
        resp = self._salida('administrador', self.ayer)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data['fecha_movimiento'], self.ayer.isoformat())

    def test_campo_no_puede_cambiar_fecha(self):
        self.assertEqual(self._salida('campo', self.ayer).status_code, status.HTTP_400_BAD_REQUEST)

    def test_inventario_no_puede_cambiar_fecha(self):
        self.assertEqual(self._salida('inventario', self.ayer).status_code, status.HTTP_400_BAD_REQUEST)

    def test_fecha_futura_no_permitida(self):
        manana = timezone.localdate() + datetime.timedelta(days=1)
        self.assertEqual(self._salida('superadmin', manana).status_code, status.HTTP_400_BAD_REQUEST)


class ListaComprasExcluidosAPITest(APITestCase):
    def setUp(self):
        usuario = crear_usuario('yajaira_lista', 'inventario')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token(usuario)}')
        alacena = Ubicacion.objects.get(nombre='alacena')
        self.producto = crear_producto(codigo='AL-901', stock_actual=0, stock_minimo=3, ubicacion=alacena)

    def test_filas_incluyen_producto(self):
        resp = self.client.get('/api/v1/inventario/lista-compras/filas/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn(self.producto.id, [fila['producto'] for fila in resp.data])

    def test_pdf_con_excluidos(self):
        resp = self.client.get('/api/v1/inventario/lista-compras/', {'excluidos': str(self.producto.id)})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp['Content-Type'], 'application/pdf')

    def test_excluidos_invalidos(self):
        resp = self.client.get('/api/v1/inventario/lista-compras/', {'excluidos': 'abc'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class ProductoVehiculosTallerTest(APITestCase):
    """Los vehículos solo se ligan a productos del Taller (varios por producto; vacío = universal)."""

    def setUp(self):
        from apps.flota.models import Vehiculo
        self.user = User.objects.create_user(username='yaj_veh', password='x', rol='superadmin')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(self.user).access_token}')
        self.cat = CategoriaInventario.objects.create(nombre='Refacciones veh test')
        self.taller = Ubicacion.objects.get_or_create(nombre='taller')[0]
        self.hangar = Ubicacion.objects.get_or_create(nombre='hangar')[0]
        mk = lambda n: Vehiculo.objects.create(nombre=n, tipo='camioneta', marca='x', modelo='y', color='z', kilometraje_actual=1)  # noqa: E731
        self.v1, self.v2 = mk('V1'), mk('V2')

    def _payload(self, ubicacion, codigo, **extra):
        return {'codigo': codigo, 'descripcion': 'Filtro', 'categoria': self.cat.id, 'ubicacion': ubicacion.id, **extra}

    def test_taller_acepta_varios_vehiculos_y_ninguno(self):
        r = self.client.post('/api/v1/inventario/productos/', self._payload(self.taller, 'TAL-001', vehiculos=[self.v1.id, self.v2.id]), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual({v['nombre'] for v in r.data['vehiculos_detalle']}, {'V1', 'V2'})
        r2 = self.client.post('/api/v1/inventario/productos/', self._payload(self.taller, 'TAL-002'), format='json')
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r2.data['vehiculos'], [])
        r3 = self.client.patch(f'/api/v1/inventario/productos/{r.data["id"]}/', {'vehiculos': [self.v1.id]}, format='json')
        self.assertEqual(r3.data['vehiculos'], [self.v1.id])

    def test_otra_ubicacion_rechaza_vehiculos(self):
        r = self.client.post('/api/v1/inventario/productos/', self._payload(self.hangar, 'HNG-001', vehiculos=[self.v1.id]), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('vehiculos', r.data)
