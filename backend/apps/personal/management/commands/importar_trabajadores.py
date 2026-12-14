"""Importa el expediente de trabajadores desde el Excel 'Concentrado Trabajadores'.

Uso:  python manage.py importar_trabajadores <ruta.xlsx> [--dry-run]

Es idempotente: si el empleado ya existe (misma CURP, o mismo nombre si no hay CURP) se
actualiza en lugar de duplicarse. No crea ni modifica usuarios del sistema.
"""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from apps.personal.models import Empleado, Familiar

COL = {  # índice (0-based) de cada columna del Excel
    'nombre': 0, 'fecha_ingreso_imss': 1, 'fecha_ingreso': 2, 'fecha_nacimiento': 3, 'lugar_nacimiento': 4,
    'ine': 6, 'rfc': 7, 'curp': 8, 'nss': 9, 'telefono': 10, 'banco': 11, 'cuenta_bancaria': 12, 'estado_civil': 13,
    'conyuge': 14, 'hijos': 15, 'escolaridad': 16, 'calle': 17, 'colonia': 18, 'cp': 19, 'ciudad': 20,
    'vivienda': 21, 'usa_whatsapp': 22, 'dependientes': 23, 'peso': 24, 'altura': 25, 'talla_camisa': 26,
    'talla_pantalon': 27, 'numero_zapatos': 28, 'enfermedades_cronicas': 29, 'alergias': 30, 'medicamentos': 31,
    'experiencia_laboral': 32, 'habilidades': 33, 'motivacion': 34, 'fortalezas': 35, 'debilidades': 36,
    'expectativas_salariales': 37, 'referencias': 38, 'beneficiarios': 39, 'alta_imss_ac': 40,
    'credito_infonavit': 41,
}
NULOS = {'', '-', 'na', 'n/a', 'ninguno', 'ninguna', 'no tiene'}


def limpio(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r'[ \t]+', ' ', str(v)).strip()


def texto(v):
    t = limpio(v)
    return '' if t.lower() in NULOS else t


def fecha(v):
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else None


def decimal(v):
    try:
        return Decimal(str(v).replace(',', '.')) if v not in (None, '') else None
    except InvalidOperation:
        return None


def vivienda(v):
    t = limpio(v).lower()
    if not t:
        return '', ''
    if t.startswith('propi'):
        return Empleado.Vivienda.PROPIA, ''
    if 'renta' in t:
        return Empleado.Vivienda.RENTA, limpio(v)
    if 'prestad' in t or 'suegr' in t or 'famili' in t:
        return Empleado.Vivienda.FAMILIAR, limpio(v)
    return Empleado.Vivienda.OTRA, limpio(v)


def parsear_hijos(v):
    """'Emmanuel (22), Fernando (19)' → [(nombre, edad)]."""
    out = []
    for parte in re.split(r',|\n| y ', limpio(v)):
        parte = parte.strip()
        if not parte or parte.lower() in NULOS:
            continue
        m = re.match(r'^(.*?)\s*\((\d+)\s*(?:años|meses|mes)?[^)]*\)', parte)
        edad = int(m.group(2)) if m and 'mes' not in parte.lower() else None
        out.append((m.group(1).strip() if m else parte, edad))
    return out


def parsear_contactos(v):
    """'Nombre/parentesco cel:877-...   Otro/parentesco cel:...' → [(nombre, parentesco, tel)]."""
    out = []
    for parte in re.split(r'\s{3,}|\n', str(v or '')):
        parte = parte.strip()
        if not parte or parte.lower() in NULOS:
            continue
        tel = re.search(r'(?:cel:?\s*)?(\d{3}[\s-]?\d{2,3}[\s-]?\d{2}[\s-]?\d{2}[\s-]?\d{0,2})\s*$', parte)
        telefono = tel.group(1).strip() if tel else ''
        resto = parte[:tel.start()].replace('cel:', '').strip() if tel else parte
        resto = re.sub(r'cel:?\s*$', '', resto).strip()
        nombre, _, parentesco = resto.partition('/')
        out.append((nombre.strip(), parentesco.strip(), telefono))
    return out


class Command(BaseCommand):
    help = 'Importa trabajadores desde el Excel de concentrado.'

    def add_arguments(self, parser):
        parser.add_argument('archivo')
        parser.add_argument('--dry-run', action='store_true', help='Muestra lo que haría sin guardar nada.')

    def handle(self, *args, archivo, dry_run, **opts):
        try:
            ws = load_workbook(archivo, data_only=True).active
        except Exception as e:  # noqa: BLE001
            raise CommandError(f'No se pudo abrir el Excel: {e}')

        creados = actualizados = 0
        with transaction.atomic():
            for fila in ws.iter_rows(min_row=3, values_only=True):
                nombre = limpio(fila[COL['nombre']]) if fila else ''
                if not nombre:
                    continue
                g = lambda k: fila[COL[k]] if len(fila) > COL[k] else None  # noqa: E731
                viv, viv_det = vivienda(g('vivienda'))
                wa = limpio(g('usa_whatsapp')).lower()
                datos = {
                    'nombre': nombre,
                    'fecha_ingreso_imss': fecha(g('fecha_ingreso_imss')), 'fecha_ingreso': fecha(g('fecha_ingreso')),
                    'fecha_nacimiento': fecha(g('fecha_nacimiento')), 'alta_imss_ac': fecha(g('alta_imss_ac')),
                    'lugar_nacimiento': limpio(g('lugar_nacimiento')),
                    'ine': limpio(g('ine')), 'rfc': limpio(g('rfc')).upper(), 'curp': limpio(g('curp')).upper(),
                    'nss': limpio(g('nss')), 'telefono': limpio(g('telefono')),
                    'banco': limpio(g('banco')), 'cuenta_bancaria': limpio(g('cuenta_bancaria')),
                    'estado_civil': limpio(g('estado_civil')), 'escolaridad': texto(g('escolaridad')),
                    'calle': limpio(g('calle')), 'colonia': limpio(g('colonia')), 'cp': limpio(g('cp')),
                    'ciudad': limpio(g('ciudad')), 'vivienda': viv, 'vivienda_detalle': viv_det,
                    'usa_whatsapp': (wa.startswith(('si', 'sí')) if wa else None),
                    'dependientes': texto(g('dependientes')),
                    'peso': decimal(g('peso')), 'altura': decimal(g('altura')),
                    'talla_camisa': limpio(g('talla_camisa')), 'talla_pantalon': limpio(g('talla_pantalon')),
                    'numero_zapatos': limpio(g('numero_zapatos')),
                    'enfermedades_cronicas': texto(g('enfermedades_cronicas')), 'alergias': texto(g('alergias')),
                    'medicamentos': texto(g('medicamentos')),
                    'experiencia_laboral': texto(g('experiencia_laboral')), 'habilidades': texto(g('habilidades')),
                    'motivacion': texto(g('motivacion')), 'fortalezas': texto(g('fortalezas')),
                    'debilidades': texto(g('debilidades')), 'expectativas_salariales': texto(g('expectativas_salariales')),
                    'referencias': texto(g('referencias')), 'credito_infonavit': texto(g('credito_infonavit')),
                }
                curp = datos['curp']
                emp = (Empleado.objects.filter(curp=curp).first() if curp else None) \
                    or Empleado.objects.filter(nombre__iexact=nombre).first()
                if emp:
                    for k, v in datos.items():
                        setattr(emp, k, v)
                    actualizados += 1
                else:
                    emp = Empleado(**datos)
                    creados += 1
                emp.save()

                # Familiares: se reemplazan los importados (cónyuge/hijos/beneficiarios) para ser idempotente.
                emp.familiares.filter(tipo__in=['conyuge', 'hijo', 'beneficiario']).delete()
                conyuge = texto(g('conyuge'))
                if conyuge:
                    Familiar.objects.create(empleado=emp, tipo='conyuge', nombre=conyuge, parentesco='Cónyuge / pareja')
                for n, edad in parsear_hijos(g('hijos')):
                    Familiar.objects.create(empleado=emp, tipo='hijo', nombre=n, parentesco='Hijo(a)', edad=edad)
                for n, par, tel in parsear_contactos(g('beneficiarios')):
                    Familiar.objects.create(empleado=emp, tipo='beneficiario', nombre=n, parentesco=par, telefono=tel)
                self.stdout.write(f'  {"~" if emp.pk and not dry_run else "+"} {nombre}: '
                                  f'{emp.familiares.count()} familiares/beneficiarios')
            if dry_run:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f'{"[DRY-RUN] " if dry_run else ""}Creados: {creados} · Actualizados: {actualizados}'))
