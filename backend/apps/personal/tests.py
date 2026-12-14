from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.models import User

from .management.commands.importar_trabajadores import parsear_contactos, parsear_hijos
from .models import Empleado, Incidencia, Prestamo
from .services import calcular_alertas, dias_vacaciones_por_antiguedad, resumen_vacaciones


def usuario(username, rol):
    return User.objects.create_user(username=username, password='rsm12345', rol=rol)


class RHAPITest(APITestCase):
    def setUp(self):
        self.superadmin = usuario('minerva_t', 'superadmin')
        self.admin = usuario('admin_t', 'administrador')
        self.campo = usuario('campo_t', 'campo')
        self.operaciones = usuario('ops_t', 'operaciones')
        self.emp = Empleado.objects.create(nombre='Prueba Uno', curp='AAAA000000HCLXXX01', fecha_ingreso=date(2020, 1, 1))

    def auth(self, u):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')

    def test_solo_admin_y_superadmin(self):
        for u, esperado in ((self.superadmin, 200), (self.admin, 200), (self.campo, 403), (self.operaciones, 403)):
            self.auth(u)
            self.assertEqual(self.client.get('/api/v1/personal/empleados/').status_code, esperado, u.rol)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/v1/personal/empleados/').status_code, 401)

    def test_alta_con_familiares(self):
        self.auth(self.admin)
        r = self.client.post('/api/v1/personal/empleados/', {'nombre': 'Nuevo', 'familiares': [
            {'tipo': 'hijo', 'nombre': 'Ana', 'edad': 8},
            {'tipo': 'emergencia', 'nombre': 'Luis', 'telefono': '877', 'domicilio': 'Calle 1'},
        ]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        emp = Empleado.objects.get(pk=r.data['id'])
        self.assertEqual(emp.familiares.count(), 2)
        self.assertEqual(emp.familiares.get(tipo='emergencia').domicilio, 'Calle 1')

    def test_curp_duplicada_rechazada(self):
        self.auth(self.admin)
        r = self.client.post('/api/v1/personal/empleados/', {'nombre': 'Otro', 'curp': 'aaaa000000hclxxx01'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('curp', r.data)

    def test_baja_requiere_fecha_y_reactivar(self):
        self.auth(self.admin)
        r = self.client.patch(f'/api/v1/personal/empleados/{self.emp.id}/', {'estatus': 'baja'})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f'/api/v1/personal/empleados/{self.emp.id}/baja/', {'fecha_baja': '2026-12-01', 'motivo_baja': 'Renuncia'})
        self.assertEqual(r.data['estatus'], 'baja')
        r = self.client.post(f'/api/v1/personal/empleados/{self.emp.id}/reactivar/')
        self.assertEqual(r.data['estatus'], 'activo')
        self.assertIsNone(r.data['fecha_baja'])

    def test_prestamo_abonos_y_liquidacion(self):
        self.auth(self.admin)
        r = self.client.post('/api/v1/personal/prestamos/', {
            'empleado': self.emp.id, 'fecha': '2026-12-01', 'monto': '1000', 'descuento_semanal': '400'})
        self.assertEqual(r.status_code, 201, r.data)
        pid = r.data['id']
        self.assertEqual(r.data['semanas_restantes'], 3)
        q = self.client.get('/api/v1/personal/prestamos/semana/')
        self.assertEqual(Decimal(str(q.data['total'])), Decimal('400'))
        for monto in ('400', '400'):
            self.assertEqual(self.client.post('/api/v1/personal/abonos/', {'prestamo': pid, 'fecha': '2026-12-15', 'monto': monto}).status_code, 201)
        # el abono no puede exceder el saldo
        self.assertEqual(self.client.post('/api/v1/personal/abonos/', {'prestamo': pid, 'fecha': '2026-12-31', 'monto': '300'}).status_code, 400)
        ultimo = self.client.post('/api/v1/personal/abonos/', {'prestamo': pid, 'fecha': '2026-12-31', 'monto': '200'})
        self.assertEqual(ultimo.status_code, 201)
        p = Prestamo.objects.get(pk=pid)
        self.assertEqual(p.estatus, 'liquidado')
        self.assertEqual(p.saldo, 0)
        # borrar un abono reabre el préstamo
        self.client.delete(f'/api/v1/personal/abonos/{ultimo.data["id"]}/')
        self.assertEqual(Prestamo.objects.get(pk=pid).estatus, 'activo')
        # con abonos no se puede eliminar el préstamo ni al empleado
        self.assertEqual(self.client.delete(f'/api/v1/personal/prestamos/{pid}/').status_code, 400)
        self.assertEqual(self.client.delete(f'/api/v1/personal/empleados/{self.emp.id}/').status_code, 400)

    def test_prestamo_a_empleado_de_baja_rechazado(self):
        self.emp.estatus = 'baja'; self.emp.fecha_baja = date(2026, 1, 1); self.emp.save()
        self.auth(self.admin)
        r = self.client.post('/api/v1/personal/prestamos/', {'empleado': self.emp.id, 'fecha': '2026-12-01', 'monto': '500', 'descuento_semanal': '100'})
        self.assertEqual(r.status_code, 400)

    def test_documento_se_descarga_solo_autenticado(self):
        self.auth(self.admin)
        r = self.client.post('/api/v1/personal/documentos/', {
            'empleado': self.emp.id, 'tipo': 'ine', 'archivo': SimpleUploadedFile('ine.pdf', b'%PDF-1.4 x')}, format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn('archivo', r.data)  # la ruta real en disco no se expone
        url = r.data['archivo_url']
        self.assertEqual(b''.join(self.client.get(url).streaming_content), b'%PDF-1.4 x')
        self.auth(self.campo)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_exportar_excel(self):
        self.auth(self.superadmin)
        r = self.client.get('/api/v1/personal/exportar/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b'PK'))


class ServiciosTest(APITestCase):
    def test_dias_vacaciones_lft(self):
        esperado = {0: 0, 1: 12, 2: 14, 5: 20, 6: 22, 10: 22, 11: 24, 16: 26}
        for anios, dias in esperado.items():
            self.assertEqual(dias_vacaciones_por_antiguedad(anios), dias, anios)

    def test_resumen_vacaciones_descuenta_tomados_del_periodo(self):
        emp = Empleado.objects.create(nombre='V', fecha_ingreso=date.today().replace(year=date.today().year - 2))
        Incidencia.objects.create(empleado=emp, tipo='vacaciones', fecha_inicio=date.today(), dias=Decimal('5'))
        Incidencia.objects.create(empleado=emp, tipo='vacaciones', fecha_inicio=date.today() - timedelta(days=500), dias=Decimal('9'))  # periodo anterior
        r = resumen_vacaciones(emp)
        self.assertEqual((r['derecho'], r['tomados'], r['disponibles']), (14, 5, 9))

    def test_alertas_cumpleanos_y_expediente_incompleto(self):
        hoy = date(2026, 12, 11)
        Empleado.objects.create(nombre='C', fecha_nacimiento=date(1990, 12, 20))
        a = calcular_alertas(hoy)
        self.assertEqual(a['cumpleanos'][0]['cumple'], 36)
        self.assertTrue(a['expedientes_incompletos'])

    def test_parseo_excel(self):
        self.assertEqual(parsear_hijos('Emmanuel (22), Fernando (19)'), [('Emmanuel', 22), ('Fernando', 19)])
        self.assertEqual(parsear_hijos('NA'), [])
        c = parsear_contactos('Luis/hermano cel:877-192-64-67      Clarisa/cuñada cel:877-149-48-16')
        self.assertEqual(c, [('Luis', 'hermano', '877-192-64-67'), ('Clarisa', 'cuñada', '877-149-48-16')])


class VacacionesYRayaTest(APITestCase):
    def setUp(self):
        self.admin = usuario('adm_v', 'administrador')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(self.admin).access_token}')
        hoy = date.today()
        self.emp = Empleado.objects.create(nombre='Vaquero', fecha_ingreso=hoy.replace(year=hoy.year - 2), sueldo_semanal=Decimal('2000'))
        self.nuevo = Empleado.objects.create(nombre='Nuevo', fecha_ingreso=hoy - timedelta(days=100))

    def _sol(self, inicio, fin, dias, emp=None, **extra):
        return self.client.post('/api/v1/personal/vacaciones/', {
            'empleado': (emp or self.emp).id, 'fecha_inicio': str(inicio), 'fecha_fin': str(fin), 'dias': dias, **extra})

    def test_flujo_aprobar_descuenta_saldo_y_cancelar_lo_devuelve(self):
        hoy = date.today()
        r = self._sol(hoy + timedelta(days=10), hoy + timedelta(days=14), 5)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['estatus'], 'pendiente')
        self.assertEqual(resumen_vacaciones(self.emp)['tomados'], 0)  # pendiente no descuenta
        ok = self.client.post(f'/api/v1/personal/vacaciones/{r.data["id"]}/aprobar/')
        self.assertEqual(ok.data['estatus'], 'aprobada')
        self.assertEqual(resumen_vacaciones(self.emp)['disponibles'], 9)  # 14 - 5
        self.client.post(f'/api/v1/personal/vacaciones/{r.data["id"]}/cancelar/')
        self.assertEqual(resumen_vacaciones(self.emp)['disponibles'], 14)
        self.assertFalse(Incidencia.objects.filter(empleado=self.emp, tipo='vacaciones').exists())

    def test_reglas(self):
        hoy = date.today()
        self.assertEqual(self._sol(hoy, hoy + timedelta(days=20), 15).status_code, 400)   # excede saldo (14)
        self.assertEqual(self._sol(hoy, hoy + timedelta(days=1), 5).status_code, 400)     # más días que el rango
        self.assertEqual(self._sol(hoy, hoy + timedelta(days=2), 3, emp=self.nuevo).status_code, 400)  # < 1 año
        self.assertEqual(self._sol(hoy, hoy + timedelta(days=4), 5, aprobar=True).status_code, 201)
        self.assertEqual(self._sol(hoy + timedelta(days=2), hoy + timedelta(days=6), 3).status_code, 400)  # empalme
        self.assertEqual(self._sol(hoy + timedelta(days=30), hoy + timedelta(days=38), 9).status_code, 201)  # justo el saldo
        self.assertEqual(self._sol(hoy + timedelta(days=50), hoy + timedelta(days=50), 1).status_code, 400)  # pendiente cuenta
        cal = self.client.get('/api/v1/personal/vacaciones/calendario/')
        self.assertEqual(len(cal.data), 1)

    def test_raya_pagar_aplica_descuento_de_prestamo_y_reabrir_lo_revierte(self):
        p = Prestamo.objects.create(empleado=self.emp, fecha=date.today(), monto=Decimal('300'), descuento_semanal=Decimal('200'))
        r = self.client.post('/api/v1/personal/rayas/', {'fecha_inicio': '2026-12-07', 'fecha_fin': '2026-12-13'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['num_empleados'], 2)
        linea = next(l for l in r.data['lineas'] if l['empleado'] == self.emp.id)
        self.assertEqual(Decimal(linea['sueldo_base']), 2000)
        self.assertEqual(Decimal(linea['descuento_prestamo']), 200)
        self.assertEqual(Decimal(linea['neto']), 1800)
        self.client.patch(f'/api/v1/personal/raya-lineas/{linea["id"]}/', {'bonos': '100', 'extras': '50'})
        self.assertEqual(Decimal(self.client.get(f'/api/v1/personal/rayas/{r.data["id"]}/').data['total']), Decimal('1950'))
        # duplicado de semana
        self.assertEqual(self.client.post('/api/v1/personal/rayas/', {'fecha_inicio': '2026-12-07', 'fecha_fin': '2026-12-13'}).status_code, 400)
        pagada = self.client.post(f'/api/v1/personal/rayas/{r.data["id"]}/pagar/', {'fecha_pago': '2026-12-12'})
        self.assertEqual(pagada.data['estatus'], 'pagada')
        self.assertEqual(Prestamo.objects.get(pk=p.pk).saldo, 100)
        # pagada: no se edita ni se paga dos veces
        self.assertEqual(self.client.patch(f'/api/v1/personal/raya-lineas/{linea["id"]}/', {'bonos': '1'}).status_code, 400)
        self.assertEqual(self.client.post(f'/api/v1/personal/rayas/{r.data["id"]}/pagar/').status_code, 400)
        self.assertEqual(self.client.delete(f'/api/v1/personal/rayas/{r.data["id"]}/').status_code, 400)
        self.assertEqual(self.client.get(f'/api/v1/personal/rayas/{r.data["id"]}/exportar/').status_code, 200)
        self.client.post(f'/api/v1/personal/rayas/{r.data["id"]}/reabrir/')
        self.assertEqual(Prestamo.objects.get(pk=p.pk).saldo, 300)

    def test_raya_descuento_mayor_al_saldo_rechazado(self):
        p = Prestamo.objects.create(empleado=self.emp, fecha=date.today(), monto=Decimal('100'), descuento_semanal=Decimal('50'))
        r = self.client.post('/api/v1/personal/rayas/', {'fecha_inicio': '2026-12-07', 'fecha_fin': '2026-12-13'})
        linea = next(l for l in r.data['lineas'] if l['empleado'] == self.emp.id)
        bad = self.client.patch(f'/api/v1/personal/raya-lineas/{linea["id"]}/', {'descuento_prestamo': '500'})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(p.saldo, 100)

    def test_sin_permiso(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(usuario("c_v", "campo")).access_token}')
        for ruta in ('vacaciones', 'rayas'):
            self.assertEqual(self.client.get(f'/api/v1/personal/{ruta}/').status_code, 403)
