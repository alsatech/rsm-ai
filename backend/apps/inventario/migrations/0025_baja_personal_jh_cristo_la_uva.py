import re

from django.conf import settings
from django.db import migrations

# Ya no laboran en la reserva. Baja lógica (no se borra) para conservar su historial.
BAJAS = {'jh', 'cristo', 'lauva', 'uva'}


def _normalizar(texto):
    return re.sub(r'[\W_]+', '', texto or '').lower()


def dar_de_baja(apps, schema_editor):
    PersonaReserva = apps.get_model('inventario', 'PersonaReserva')
    for persona in PersonaReserva.objects.filter(activo=True):
        if _normalizar(persona.nombre) in BAJAS:
            persona.activo = False
            persona.save(update_fields=['activo'])

    User = apps.get_model('users', 'User')
    for usuario in User.objects.filter(is_active=True, rol='campo'):
        nombres = (usuario.username, usuario.first_name, f'{usuario.first_name}{usuario.last_name}')
        if any(_normalizar(n) in BAJAS for n in nombres):
            usuario.is_active = False
            usuario.save(update_fields=['is_active'])
            print(f'\n  Usuario dado de baja: {usuario.username}')


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0024_precarga_personal_reserva'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(dar_de_baja, migrations.RunPython.noop),
    ]
