from django.db.models.signals import pre_save
from django.dispatch import receiver

from .duplicados import calcular_hash
from .models import Factura


@receiver(pre_save, sender=Factura)
def calcular_mes_reporte(sender, instance, **kwargs):
    """mes_reporte sigue a `fecha` (aunque se edite después) salvo que se haya elegido a mano
    (`mes_reporte_manual`), p. ej. una factura de noviembre que se reporta en diciembre."""
    if instance.fecha and not (instance.mes_reporte_manual and instance.mes_reporte):
        instance.mes_reporte = f'{instance.fecha.year}-{instance.fecha.month:02d}'


@receiver(pre_save, sender=Factura)
def calcular_archivo_hash(sender, instance, **kwargs):
    if not instance.archivo:
        instance.archivo_hash = ''
    elif not instance.archivo._committed or not instance.archivo_hash:
        instance.archivo_hash = calcular_hash(instance.archivo)
