"""Reglas de negocio de RH: vacaciones (LFT 2023), alertas y utilidades de fecha."""
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    AbonoPrestamo, Capacitacion, DocumentoEmpleado, Empleado, Incidencia, Prestamo, Raya, RayaLinea,
    SolicitudVacaciones,
)


def dias_vacaciones_por_antiguedad(anios):
    """Días de vacaciones por año de servicio cumplido — reforma 'Vacaciones Dignas' (LFT art. 76)."""
    if anios < 1:
        return 0
    tabla = {1: 12, 2: 14, 3: 16, 4: 18, 5: 20}
    if anios in tabla:
        return tabla[anios]
    # 6-10: 22; después +2 cada 5 años
    return 22 + 2 * ((anios - 6) // 5)


def _aniversario(base, anios):
    try:
        return base.replace(year=base.year + anios)
    except ValueError:  # 29 de febrero
        return base.replace(year=base.year + anios, day=28)


def resumen_vacaciones(empleado, hoy=None):
    hoy = hoy or date.today()
    base = empleado.fecha_base_antiguedad
    if not base:
        return None
    anios = empleado.antiguedad_anios or 0
    derecho = dias_vacaciones_por_antiguedad(anios)
    if anios < 1:
        return {'anios': anios, 'derecho': 0, 'tomados': 0, 'disponibles': 0, 'periodo_inicio': None,
                'proximo_aniversario': _aniversario(base, 1)}
    inicio = _aniversario(base, anios)
    tomados = (
        empleado.incidencias.filter(tipo=Incidencia.Tipo.VACACIONES, fecha_inicio__gte=inicio)
        .aggregate(t=Sum('dias'))['t'] or 0
    )
    return {
        'anios': anios,
        'derecho': derecho,
        'tomados': tomados,
        'disponibles': derecho - tomados,
        'periodo_inicio': inicio,
        'proximo_aniversario': _aniversario(base, anios + 1),
        'prima_vacacional_dias': round(derecho * 0.25, 2),
    }


def _proxima_fecha_anual(fecha, hoy):
    """Próxima ocurrencia (cumpleaños / aniversario) de una fecha, hoy incluido."""
    try:
        prox = fecha.replace(year=hoy.year)
    except ValueError:
        prox = fecha.replace(year=hoy.year, day=28)
    if prox < hoy:
        try:
            prox = fecha.replace(year=hoy.year + 1)
        except ValueError:
            prox = fecha.replace(year=hoy.year + 1, day=28)
    return prox


def calcular_alertas(hoy=None, dias_aviso=30):
    hoy = hoy or date.today()
    limite = hoy + timedelta(days=dias_aviso)
    activos = Empleado.objects.filter(estatus=Empleado.Estatus.ACTIVO)
    alertas = {'documentos_por_vencer': [], 'capacitaciones_por_vencer': [], 'cumpleanos': [],
               'aniversarios': [], 'expedientes_incompletos': [], 'prestamos_activos': 0}

    for d in DocumentoEmpleado.objects.filter(
        empleado__estatus=Empleado.Estatus.ACTIVO, fecha_vencimiento__isnull=False, fecha_vencimiento__lte=limite,
    ).select_related('empleado'):
        alertas['documentos_por_vencer'].append({
            'empleado_id': d.empleado_id, 'empleado': d.empleado.nombre, 'detalle': d.get_tipo_display(),
            'fecha': d.fecha_vencimiento, 'vencido': d.fecha_vencimiento < hoy,
        })
    for c in Capacitacion.objects.filter(
        empleado__estatus=Empleado.Estatus.ACTIVO, fecha_vencimiento__isnull=False, fecha_vencimiento__lte=limite,
    ).select_related('empleado'):
        alertas['capacitaciones_por_vencer'].append({
            'empleado_id': c.empleado_id, 'empleado': c.empleado.nombre, 'detalle': c.nombre,
            'fecha': c.fecha_vencimiento, 'vencido': c.fecha_vencimiento < hoy,
        })

    campos_clave = {'curp': 'CURP', 'rfc': 'RFC', 'nss': 'NSS', 'telefono': 'teléfono', 'puesto': 'puesto',
                    'banco': 'banco', 'cuenta_bancaria': 'cuenta bancaria'}
    for e in activos:
        if e.fecha_nacimiento:
            prox = _proxima_fecha_anual(e.fecha_nacimiento, hoy)
            if prox <= limite:
                alertas['cumpleanos'].append({
                    'empleado_id': e.id, 'empleado': e.nombre, 'fecha': prox, 'cumple': prox.year - e.fecha_nacimiento.year,
                })
        base = e.fecha_base_antiguedad
        if base:
            prox = _proxima_fecha_anual(base, hoy)
            if prox <= limite and prox.year - base.year >= 1:
                alertas['aniversarios'].append({
                    'empleado_id': e.id, 'empleado': e.nombre, 'fecha': prox, 'anios': prox.year - base.year,
                })
        faltan = [label for campo, label in campos_clave.items() if not getattr(e, campo)]
        if not e.fecha_ingreso_imss:
            faltan.append('fecha de ingreso IMSS')
        if faltan:
            alertas['expedientes_incompletos'].append({'empleado_id': e.id, 'empleado': e.nombre, 'faltan': faltan})

    for clave in ('documentos_por_vencer', 'capacitaciones_por_vencer', 'cumpleanos', 'aniversarios'):
        alertas[clave].sort(key=lambda a: a['fecha'])
    alertas['prestamos_activos'] = Prestamo.objects.filter(estatus=Prestamo.Estatus.ACTIVO).count()
    return alertas


# ───────────── Vacaciones: solicitudes ─────────────
class ReglaNegocio(Exception):
    """Error de validación de negocio con mensaje listo para mostrar al usuario."""


def validar_solicitud(emp, inicio, fin, dias, excluir=None):
    if emp.estatus != Empleado.Estatus.ACTIVO:
        raise ReglaNegocio('El empleado está dado de baja.')
    if fin < inicio:
        raise ReglaNegocio('La fecha final no puede ser anterior a la inicial.')
    if dias > (fin - inicio).days + 1:
        raise ReglaNegocio('Los días solicitados exceden el rango de fechas.')
    r = resumen_vacaciones(emp)
    if r is None:
        raise ReglaNegocio('El empleado no tiene fecha de ingreso; captúrala en su expediente.')
    if not r['derecho']:
        raise ReglaNegocio('Aún no cumple 1 año de antigüedad.')
    activas = emp.solicitudes_vacaciones.filter(estatus__in=['pendiente', 'aprobada'])
    if excluir:
        activas = activas.exclude(pk=excluir.pk)
    if activas.filter(fecha_inicio__lte=fin, fecha_fin__gte=inicio).exists():
        raise ReglaNegocio('Ya hay vacaciones solicitadas o aprobadas que se empalman con esas fechas.')
    pendientes = activas.filter(estatus='pendiente', fecha_inicio__gte=r['periodo_inicio']).aggregate(t=Sum('dias'))['t'] or 0
    libres = Decimal(r['disponibles']) - pendientes
    if dias > libres:
        raise ReglaNegocio(f'Solo quedan {libres} día(s) disponibles en el periodo (contando solicitudes pendientes).')


@transaction.atomic
def aprobar_solicitud(sol, usuario):
    if sol.estatus != SolicitudVacaciones.Estatus.PENDIENTE:
        raise ReglaNegocio('Solo se pueden aprobar solicitudes pendientes.')
    validar_solicitud(sol.empleado, sol.fecha_inicio, sol.fecha_fin, sol.dias, excluir=sol)
    sol.incidencia = Incidencia.objects.create(
        empleado=sol.empleado, tipo=Incidencia.Tipo.VACACIONES, fecha_inicio=sol.fecha_inicio, fecha_fin=sol.fecha_fin,
        dias=sol.dias, descripcion='Vacaciones aprobadas', registrado_por=usuario,
    )
    sol.estatus = SolicitudVacaciones.Estatus.APROBADA
    sol.resuelta_por, sol.resuelta_en = usuario, timezone.now()
    sol.save()
    return sol


@transaction.atomic
def cancelar_solicitud(sol):
    if sol.estatus not in (SolicitudVacaciones.Estatus.PENDIENTE, SolicitudVacaciones.Estatus.APROBADA):
        raise ReglaNegocio('Esta solicitud ya no se puede cancelar.')
    if sol.incidencia_id:
        sol.incidencia.delete()
        sol.incidencia = None
    sol.estatus = SolicitudVacaciones.Estatus.CANCELADA
    sol.save()
    return sol


# ───────────── Raya semanal ─────────────
@transaction.atomic
def crear_raya(inicio, fin, notas, usuario):
    if fin < inicio:
        raise ReglaNegocio('La fecha final no puede ser anterior a la inicial.')
    raya = Raya.objects.create(fecha_inicio=inicio, fecha_fin=fin, notas=notas, creada_por=usuario)
    for emp in Empleado.objects.filter(estatus=Empleado.Estatus.ACTIVO):
        linea = RayaLinea(raya=raya, empleado=emp, sueldo_base=emp.sueldo_semanal or Decimal('0'))
        prestamo = emp.prestamos.filter(estatus=Prestamo.Estatus.ACTIVO).order_by('fecha', 'id').first()
        if prestamo:
            linea.prestamo = prestamo
            linea.descuento_prestamo = min(prestamo.descuento_semanal, prestamo.saldo)
        linea.save()
    return raya


@transaction.atomic
def pagar_raya(raya, fecha_pago):
    raya = Raya.objects.select_for_update().get(pk=raya.pk)
    if raya.estatus != Raya.Estatus.BORRADOR:
        raise ReglaNegocio('Esta raya ya fue pagada.')
    lineas = list(raya.lineas.select_related('empleado', 'prestamo'))
    if not lineas:
        raise ReglaNegocio('La raya no tiene empleados.')
    por_prestamo = {}
    for l in lineas:
        if l.neto < 0:
            raise ReglaNegocio(f'El neto de {l.empleado.nombre} es negativo; revisa sus deducciones.')
        if l.descuento_prestamo > 0:
            if not l.prestamo_id:
                raise ReglaNegocio(f'{l.empleado.nombre} tiene descuento de préstamo pero no préstamo ligado.')
            por_prestamo[l.prestamo_id] = por_prestamo.get(l.prestamo_id, Decimal('0')) + l.descuento_prestamo
    for l in lineas:
        if l.descuento_prestamo > 0:
            p = l.prestamo
            if p.estatus != Prestamo.Estatus.ACTIVO or por_prestamo[p.id] > p.saldo:
                raise ReglaNegocio(f'El descuento de {l.empleado.nombre} excede el saldo del préstamo o el préstamo ya no está activo.')
    for l in lineas:
        if l.descuento_prestamo > 0:
            l.abono = AbonoPrestamo.objects.create(
                prestamo=l.prestamo, fecha=fecha_pago, monto=l.descuento_prestamo, tipo=AbonoPrestamo.Tipo.DESCUENTO,
                notas=f'Raya {raya.fecha_inicio:%d/%m/%Y} al {raya.fecha_fin:%d/%m/%Y}',
            )
            l.save(update_fields=['abono'])
            l.prestamo.actualizar_estatus()
    raya.estatus, raya.fecha_pago = Raya.Estatus.PAGADA, fecha_pago
    raya.save(update_fields=['estatus', 'fecha_pago'])
    return raya


@transaction.atomic
def reabrir_raya(raya):
    raya = Raya.objects.select_for_update().get(pk=raya.pk)
    if raya.estatus != Raya.Estatus.PAGADA:
        raise ReglaNegocio('La raya no está pagada.')
    for l in raya.lineas.select_related('abono__prestamo'):
        if l.abono_id:
            prestamo = l.abono.prestamo
            l.abono.delete()
            prestamo.actualizar_estatus()
    raya.estatus, raya.fecha_pago = Raya.Estatus.BORRADOR, None
    raya.save(update_fields=['estatus', 'fecha_pago'])
    return raya
