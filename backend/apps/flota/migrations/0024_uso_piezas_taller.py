from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('flota', '0023_movimientovehiculo')]

    operations = [
        migrations.RenameField('movimientovehiculo', 'requirio_compra', 'uso_piezas'),
    ]
