from django.core.files.base import ContentFile

from .duplicados import factura_de
from .models import Factura


def archivo_nombre(campo_archivo):
    return campo_archivo.name.rsplit('/', 1)[-1]


def crear_factura_desde_compra(compra, registrado_por):
    """Convierte una Compra de Inventario en una Factura de Facturación. Idempotente por
    referencia_id: si la compra ya se importó (manual o automáticamente al enviar una
    Relación de Compras) devuelve la Factura existente en vez de duplicarla."""
    existente = factura_de(Factura.ModuloOrigen.INVENTARIO, compra.id)
    if existente:
        return existente, False

    factura = Factura(
        numero_factura=f'INV-{compra.id}',
        fecha=compra.fecha_compra,
        concepto=compra.proveedor or f'Compra de inventario #{compra.id}',
        importe=compra.monto_total,
        modulo_origen=Factura.ModuloOrigen.INVENTARIO,
        referencia_id=compra.id,
        referencia_descripcion=f'Compra de inventario #{compra.id}',
        notas=compra.notas,
        registrado_por=registrado_por,
    )
    if compra.foto_factura:
        factura.archivo.save(
            archivo_nombre(compra.foto_factura), ContentFile(compra.foto_factura.read()), save=False,
        )
    factura.save()
    return factura, True


def crear_factura_desde_mantenimiento(mov, registrado_por):
    """Convierte un registro de mantenimiento de Flota (con costo y factura) en una Factura. Idempotente por referencia_id."""
    existente = factura_de(Factura.ModuloOrigen.FLOTA, mov.id)
    if existente:
        return existente, False
    factura = Factura(
        numero_factura=f'FLO-{mov.id}',
        fecha=mov.fecha,
        concepto=(mov.proveedor.nombre if mov.proveedor_id else mov.concepto)[:300],
        importe=mov.costo,
        modulo_origen=Factura.ModuloOrigen.FLOTA,
        referencia_id=mov.id,
        referencia_descripcion=f'Mantenimiento {mov.vehiculo.nombre} — {mov.concepto}'[:200],
        notas=mov.motivo,
        registrado_por=registrado_por,
    )
    if mov.factura:
        factura.archivo.save(archivo_nombre(mov.factura), ContentFile(mov.factura.read()), save=False)
    factura.save()
    return factura, True
