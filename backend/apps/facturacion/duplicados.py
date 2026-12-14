"""Detección y resolución de facturas repetidas.

`bloqueo`: es la misma sin lugar a duda (mismo archivo e importe, o mismo folio y proveedor).
`aviso`: puede serlo (mismo archivo con otro importe, o mismo importe con fecha cercana).
"""
import hashlib
import re
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import Factura, NoDuplicado, VinculoFactura

DIAS_CERCANOS = 3
# Folios que pone el sistema al importar: no sirven para comparar contra el folio real.
FOLIO_AUTOMATICO = re.compile(r'^(INV-\d+|FLO-\d+|CMP\d{4}-\d+)$')


def calcular_hash(archivo):
    """SHA-256 del contenido; '' si no hay archivo o no se puede leer."""
    if not archivo:
        return ''
    h = hashlib.sha256()
    try:
        archivo.open('rb')
        archivo.seek(0)
        for parte in iter(lambda: archivo.read(65536), b''):
            h.update(parte)
        archivo.seek(0)
    except (OSError, ValueError):
        return ''
    return h.hexdigest()


def _normalizar(texto):
    sin_acentos = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]', '', sin_acentos.lower())


def buscar_candidatas(*, archivo_hash='', numero_factura='', concepto='', importe=None, fecha=None, excluir=None):
    """Facturas que podrían ser la misma. Regresa [(factura, nivel, motivo)], bloqueos primero."""
    numero = (numero_factura or '').strip()
    if FOLIO_AUTOMATICO.match(numero):
        numero = ''
    filtro = Q(pk__in=[])
    if archivo_hash:
        filtro |= Q(archivo_hash=archivo_hash)
    if numero:
        filtro |= Q(numero_factura__iexact=numero)
    if importe is not None and fecha:
        margen = timedelta(days=DIAS_CERCANOS)
        filtro |= Q(importe=importe, fecha__range=(fecha - margen, fecha + margen))

    qs = Factura.objects.filter(filtro).select_related('registrado_por')
    if excluir:
        descartadas = NoDuplicado.objects.filter(Q(factura_a=excluir) | Q(factura_b=excluir))
        ids = {excluir.pk}
        for d in descartadas:
            ids.update((d.factura_a_id, d.factura_b_id))
        qs = qs.exclude(pk__in=ids)

    resultado = []
    for f in qs:
        mismo_archivo = bool(archivo_hash) and f.archivo_hash == archivo_hash
        mismo_importe = importe is not None and f.importe == importe
        cercana = mismo_importe and fecha and abs((f.fecha - fecha).days) <= DIAS_CERCANOS
        mismo_folio = (numero and f.numero_factura.strip().lower() == numero.lower()
                       and _normalizar(f.concepto) == _normalizar(concepto))
        if mismo_archivo and mismo_importe:
            resultado.append((f, 'bloqueo', 'Mismo archivo e importe'))
        elif mismo_folio:
            resultado.append((f, 'bloqueo', 'Mismo folio y proveedor'))
        elif mismo_archivo:
            resultado.append((f, 'aviso', 'Mismo archivo con otro importe'))
        elif cercana:
            resultado.append((f, 'aviso', 'Mismo importe y fecha cercana'))
    return sorted(resultado, key=lambda r: (r[1] != 'bloqueo', r[0].pk))


def resumen(factura, nivel, motivo):
    usuario = factura.registrado_por
    return {
        'id': factura.id, 'folio_interno': factura.folio_interno, 'numero_factura': factura.numero_factura,
        'fecha': factura.fecha.isoformat(), 'concepto': factura.concepto, 'importe': str(factura.importe),
        'modulo_origen_display': factura.get_modulo_origen_display(),
        'registrado_por': usuario.get_full_name() or usuario.username,
        'archivo': factura.archivo.url if factura.archivo else None,
        'nivel': nivel, 'motivo': motivo,
    }


class PosibleDuplicado(APIException):
    status_code = status.HTTP_409_CONFLICT

    def __init__(self, candidatas, detail=None):
        nivel = 'bloqueo' if any(n == 'bloqueo' for _, n, _ in candidatas) else 'aviso'
        super().__init__()
        folios = ', '.join(f.folio_interno for f, _, _ in candidatas)
        # Se asigna directo para que DRF no convierta los números y nulos a texto.
        self.detail = {
            'detail': detail or (f'Esta factura ya está registrada ({folios}).' if nivel == 'bloqueo'
                                 else f'Parece que ya está registrada ({folios}).'),
            'nivel': nivel,
            'candidatas': [resumen(*c) for c in candidatas],
        }


def descartar(factura_x, factura_y, motivo, usuario):
    """Deja constancia de que dos facturas parecidas son distintas."""
    a, b = sorted((factura_x, factura_y), key=lambda f: f.pk)
    NoDuplicado.objects.get_or_create(factura_a=a, factura_b=b, defaults={'motivo': motivo, 'usuario': usuario})


def pares_sin_resolver(mes=None):
    facturas = Factura.objects.select_related('registrado_por')
    if mes:
        facturas = facturas.filter(mes_reporte=mes)
    vistos, pares = set(), []
    for f in facturas:
        for otra, nivel, motivo in buscar_candidatas(
            archivo_hash=f.archivo_hash, numero_factura=f.numero_factura, concepto=f.concepto,
            importe=f.importe, fecha=f.fecha, excluir=f,
        ):
            clave = frozenset((f.pk, otra.pk))
            if clave not in vistos:
                vistos.add(clave)
                pares.append({'nivel': nivel, 'motivo': motivo,
                              'facturas': [resumen(x, nivel, motivo) for x in sorted((f, otra), key=lambda x: x.pk)]})
    return pares


def factura_de(modulo, referencia_id):
    """La factura que ya representa a esa compra/mantenimiento, importada o vinculada."""
    factura = Factura.objects.filter(modulo_origen=modulo, referencia_id=referencia_id).first()
    if factura:
        return factura
    vinculo = VinculoFactura.objects.filter(modulo=modulo, referencia_id=referencia_id).select_related('factura').first()
    return vinculo.factura if vinculo else None


def referencias_ocupadas(modulo):
    ids = set(Factura.objects.filter(modulo_origen=modulo).values_list('referencia_id', flat=True))
    ids.update(VinculoFactura.objects.filter(modulo=modulo).values_list('referencia_id', flat=True))
    return ids


def vincular(factura, modulo, referencia_id, descripcion, usuario):
    VinculoFactura.objects.create(
        factura=factura, modulo=modulo, referencia_id=referencia_id,
        descripcion=descripcion[:200], vinculado_por=usuario,
    )
    if factura.modulo_origen == Factura.ModuloOrigen.OTRO and not factura.referencia_id:
        factura.modulo_origen = modulo
        factura.save()


@transaction.atomic
def unificar(conservar, eliminar, usuario):
    """Dos registros de la misma factura: queda `conservar` con las referencias de ambas."""
    if eliminar.referencia_id:
        vincular(conservar, eliminar.modulo_origen, eliminar.referencia_id, eliminar.referencia_descripcion, usuario)
    eliminar.vinculos.update(factura=conservar)
    if not conservar.archivo and eliminar.archivo:
        conservar.archivo = eliminar.archivo.name
        conservar.archivo_hash = eliminar.archivo_hash
        conservar.save()
    eliminar.delete()
