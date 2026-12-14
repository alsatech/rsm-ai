import hashlib

from django.db import migrations


def calcular(apps, schema_editor):
    Factura = apps.get_model('facturacion', 'Factura')
    for f in Factura.objects.exclude(archivo='').exclude(archivo=None):
        try:
            with f.archivo.open('rb') as archivo:
                digest = hashlib.sha256(archivo.read()).hexdigest()
        except OSError:
            continue
        Factura.objects.filter(pk=f.pk).update(archivo_hash=digest)


class Migration(migrations.Migration):
    dependencies = [('facturacion', '0003_factura_archivo_hash_noduplicado_vinculofactura')]
    operations = [migrations.RunPython(calcular, migrations.RunPython.noop)]
