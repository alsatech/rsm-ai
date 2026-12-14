from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('personal', '0001_initial')]

    operations = [
        migrations.RenameField('empleado', 'sueldo_quincenal', 'sueldo_semanal'),
        migrations.RenameField('prestamo', 'descuento_quincenal', 'descuento_semanal'),
    ]
