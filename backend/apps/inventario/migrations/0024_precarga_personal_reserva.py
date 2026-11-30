from django.db import migrations

# Personal de campo listado en CLAUDE.md. Se agregan más desde la salida de alimentos.
PERSONAL = ('Beto', 'Chino', 'Cristo', 'Efraín (Chilo)', 'JH', 'La Uva', 'Luis Eduardo')


def precargar(apps, schema_editor):
    PersonaReserva = apps.get_model('inventario', 'PersonaReserva')
    for nombre in PERSONAL:
        PersonaReserva.objects.get_or_create(nombre=nombre)


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0023_personareserva_movimientoinventario_tiempo_comida_and_more'),
    ]

    operations = [
        migrations.RunPython(precargar, migrations.RunPython.noop),
    ]
