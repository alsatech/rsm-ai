import os
import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum


def ruta_archivo_rh(instance, filename):
    """Nombre aleatorio: los expedientes llevan INE, contratos, etc. y no deben ser adivinables."""
    ext = os.path.splitext(filename)[1].lower()[:10]
    return f'personal/{instance.empleado_id}/{uuid.uuid4().hex}{ext}'


class Empleado(models.Model):
    class Estatus(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        BAJA = 'baja', 'Baja'

    class Vivienda(models.TextChoices):
        PROPIA = 'propia', 'Propia'
        RENTA = 'renta', 'Renta'
        FAMILIAR = 'familiar', 'Familiar / prestada'
        OTRA = 'otra', 'Otra'

    # Laboral
    nombre = models.CharField(max_length=150)
    puesto = models.CharField(max_length=100, blank=True)
    area = models.CharField(max_length=100, blank=True)
    estatus = models.CharField(max_length=10, choices=Estatus.choices, default=Estatus.ACTIVO)
    fecha_ingreso_imss = models.DateField(null=True, blank=True)
    fecha_ingreso = models.DateField(null=True, blank=True, help_text='Fecha de entrada a laborar.')
    fecha_baja = models.DateField(null=True, blank=True)
    motivo_baja = models.CharField(max_length=200, blank=True)
    alta_imss_ac = models.DateField(null=True, blank=True, help_text='Fecha de alta ante IMSS por la AC.')
    credito_infonavit = models.CharField(max_length=100, blank=True)
    sueldo_semanal = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))],
    )
    expectativas_salariales = models.CharField(max_length=200, blank=True)

    # Identificación
    fecha_nacimiento = models.DateField(null=True, blank=True)
    lugar_nacimiento = models.CharField(max_length=150, blank=True)
    ine = models.CharField(max_length=30, blank=True)
    rfc = models.CharField(max_length=13, blank=True)
    curp = models.CharField(max_length=18, blank=True)
    nss = models.CharField(max_length=15, blank=True)

    # Contacto y domicilio
    telefono = models.CharField(max_length=80, blank=True)
    usa_whatsapp = models.BooleanField(null=True, blank=True)
    calle = models.CharField(max_length=200, blank=True)
    colonia = models.CharField(max_length=150, blank=True)
    cp = models.CharField(max_length=10, blank=True)
    ciudad = models.CharField(max_length=100, blank=True)
    vivienda = models.CharField(max_length=10, choices=Vivienda.choices, blank=True)
    vivienda_detalle = models.CharField(max_length=150, blank=True)

    # Bancarios
    banco = models.CharField(max_length=60, blank=True)
    cuenta_bancaria = models.CharField(max_length=60, blank=True)

    # Familia
    estado_civil = models.CharField(max_length=30, blank=True)
    escolaridad = models.CharField(max_length=120, blank=True)
    dependientes = models.CharField(max_length=120, blank=True)

    # Salud y tallas
    peso = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    altura = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    talla_camisa = models.CharField(max_length=20, blank=True)
    talla_pantalon = models.CharField(max_length=20, blank=True)
    numero_zapatos = models.CharField(max_length=20, blank=True)
    tipo_sangre = models.CharField(max_length=5, blank=True)
    enfermedades_cronicas = models.CharField(max_length=300, blank=True)
    alergias = models.CharField(max_length=300, blank=True)
    medicamentos = models.CharField(max_length=300, blank=True)

    # Perfil
    experiencia_laboral = models.TextField(blank=True)
    habilidades = models.TextField(blank=True)
    motivacion = models.TextField(blank=True)
    fortalezas = models.TextField(blank=True)
    debilidades = models.TextField(blank=True)
    referencias = models.TextField(blank=True)

    notas = models.TextField(blank=True)
    foto = models.ImageField(upload_to=ruta_archivo_rh, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Empleado'
        verbose_name_plural = 'Empleados'

    def __str__(self):
        return self.nombre

    @property
    def edad(self):
        if not self.fecha_nacimiento:
            return None
        hoy = date.today()
        n = self.fecha_nacimiento
        return hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))

    @property
    def fecha_base_antiguedad(self):
        return self.fecha_ingreso or self.fecha_ingreso_imss

    @property
    def antiguedad_anios(self):
        base = self.fecha_base_antiguedad
        if not base:
            return None
        fin = self.fecha_baja or date.today()
        return fin.year - base.year - ((fin.month, fin.day) < (base.month, base.day))


class Familiar(models.Model):
    class Tipo(models.TextChoices):
        CONYUGE = 'conyuge', 'Cónyuge / pareja'
        HIJO = 'hijo', 'Hijo(a)'
        EMERGENCIA = 'emergencia', 'Contacto de emergencia'
        BENEFICIARIO = 'beneficiario', 'Beneficiario'
        OTRO = 'otro', 'Otro'

    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='familiares')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    nombre = models.CharField(max_length=150)
    parentesco = models.CharField(max_length=60, blank=True)
    edad = models.PositiveSmallIntegerField(null=True, blank=True)
    telefono = models.CharField(max_length=40, blank=True)
    domicilio = models.CharField(max_length=300, blank=True)
    porcentaje_beneficio = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    notas = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['tipo', 'nombre']

    def __str__(self):
        return f'{self.nombre} ({self.get_tipo_display()})'


class DocumentoEmpleado(models.Model):
    class Tipo(models.TextChoices):
        CONTRATO = 'contrato', 'Contrato'
        INE = 'ine', 'INE'
        CURP = 'curp', 'CURP'
        RFC = 'rfc', 'Constancia fiscal (RFC)'
        ACTA_NACIMIENTO = 'acta_nacimiento', 'Acta de nacimiento'
        COMPROBANTE_DOMICILIO = 'comprobante_domicilio', 'Comprobante de domicilio'
        IMSS = 'imss', 'Alta / constancia IMSS'
        CV = 'cv', 'Currículum'
        CERTIFICADO_MEDICO = 'certificado_medico', 'Certificado médico'
        CARTA_RECOMENDACION = 'carta_recomendacion', 'Carta de recomendación'
        ACTA_ADMINISTRATIVA = 'acta_administrativa', 'Acta administrativa'
        FINIQUITO = 'finiquito', 'Finiquito / renuncia'
        OTRO = 'otro', 'Otro'

    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='documentos')
    tipo = models.CharField(max_length=25, choices=Tipo.choices)
    descripcion = models.CharField(max_length=200, blank=True)
    archivo = models.FileField(upload_to=ruta_archivo_rh)
    fecha_documento = models.DateField(null=True, blank=True)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class Incidencia(models.Model):
    """Faltas, retardos, permisos, incapacidades, vacaciones, actas y reconocimientos."""

    class Tipo(models.TextChoices):
        VACACIONES = 'vacaciones', 'Vacaciones'
        PERMISO = 'permiso', 'Permiso'
        FALTA = 'falta', 'Falta'
        RETARDO = 'retardo', 'Retardo'
        INCAPACIDAD = 'incapacidad', 'Incapacidad IMSS'
        ACTA = 'acta', 'Acta administrativa / sanción'
        RECONOCIMIENTO = 'reconocimiento', 'Reconocimiento'

    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='incidencias')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True)
    dias = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal('1'), validators=[MinValueValidator(Decimal('0'))])
    con_goce_sueldo = models.BooleanField(default=True)
    descripcion = models.CharField(max_length=300, blank=True)
    archivo = models.FileField(upload_to=ruta_archivo_rh, null=True, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_inicio', '-created_at']
        verbose_name_plural = 'Incidencias'


class Capacitacion(models.Model):
    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='capacitaciones')
    nombre = models.CharField(max_length=200)
    institucion = models.CharField(max_length=150, blank=True)
    fecha = models.DateField()
    horas = models.PositiveSmallIntegerField(null=True, blank=True)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    constancia = models.FileField(upload_to=ruta_archivo_rh, null=True, blank=True)
    notas = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name_plural = 'Capacitaciones'


class EquipoEntregado(models.Model):
    """Uniforme, EPP, herramienta, radio, llaves, etc. entregado al trabajador."""

    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='equipo')
    descripcion = models.CharField(max_length=200)
    cantidad = models.PositiveSmallIntegerField(default=1)
    fecha_entrega = models.DateField()
    fecha_devolucion = models.DateField(null=True, blank=True)
    notas = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-fecha_entrega']
        verbose_name_plural = 'Equipo entregado'


class SolicitudVacaciones(models.Model):
    class Estatus(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        APROBADA = 'aprobada', 'Aprobada'
        RECHAZADA = 'rechazada', 'Rechazada'
        CANCELADA = 'cancelada', 'Cancelada'

    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name='solicitudes_vacaciones')
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    dias = models.DecimalField(max_digits=5, decimal_places=1, validators=[MinValueValidator(Decimal('0.5'))])
    estatus = models.CharField(max_length=10, choices=Estatus.choices, default=Estatus.PENDIENTE)
    notas = models.CharField(max_length=300, blank=True)
    motivo_rechazo = models.CharField(max_length=300, blank=True)
    incidencia = models.OneToOneField(Incidencia, on_delete=models.SET_NULL, null=True, blank=True, related_name='solicitud')
    solicitada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    resuelta_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    resuelta_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_inicio', '-id']
        verbose_name_plural = 'Solicitudes de vacaciones'


class Prestamo(models.Model):
    class Estatus(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        LIQUIDADO = 'liquidado', 'Liquidado'
        CANCELADO = 'cancelado', 'Cancelado'

    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='prestamos')
    fecha = models.DateField()
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    descuento_semanal = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))],
    )
    motivo = models.CharField(max_length=200, blank=True)
    estatus = models.CharField(max_length=10, choices=Estatus.choices, default=Estatus.ACTIVO)
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f'Préstamo #{self.pk} — {self.empleado} (${self.monto})'

    @property
    def total_abonado(self):
        return self.abonos.aggregate(t=Sum('monto'))['t'] or Decimal('0')

    @property
    def saldo(self):
        return self.monto - self.total_abonado

    def actualizar_estatus(self):
        """Marca como liquidado cuando el saldo llega a cero (o reabre si se borra un abono)."""
        if self.estatus == self.Estatus.CANCELADO:
            return
        nuevo = self.Estatus.LIQUIDADO if self.saldo <= 0 else self.Estatus.ACTIVO
        if nuevo != self.estatus:
            self.estatus = nuevo
            self.save(update_fields=['estatus'])


class AbonoPrestamo(models.Model):
    class Tipo(models.TextChoices):
        DESCUENTO = 'descuento', 'Descuento semanal'
        EXTRA = 'extra', 'Abono extra'

    prestamo = models.ForeignKey(Prestamo, on_delete=models.CASCADE, related_name='abonos')
    fecha = models.DateField()
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.DESCUENTO)
    notas = models.CharField(max_length=200, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']


class Raya(models.Model):
    """Pago semanal a trabajadores. En borrador se edita; al pagarla se aplican los descuentos de préstamos."""

    class Estatus(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        PAGADA = 'pagada', 'Pagada'

    fecha_inicio = models.DateField(unique=True)
    fecha_fin = models.DateField()
    estatus = models.CharField(max_length=10, choices=Estatus.choices, default=Estatus.BORRADOR)
    fecha_pago = models.DateField(null=True, blank=True)
    notas = models.CharField(max_length=300, blank=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_inicio']
        verbose_name_plural = 'Rayas'

    @property
    def total(self):
        return sum((l.neto for l in self.lineas.all()), Decimal('0'))


class RayaLinea(models.Model):
    raya = models.ForeignKey(Raya, on_delete=models.CASCADE, related_name='lineas')
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='lineas_raya')
    sueldo_base = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    extras = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    bonos = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    deducciones = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    prestamo = models.ForeignKey(Prestamo, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    descuento_prestamo = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    abono = models.OneToOneField(AbonoPrestamo, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    notas = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['empleado__nombre']
        constraints = [models.UniqueConstraint(fields=['raya', 'empleado'], name='unica_linea_por_empleado_y_raya')]

    @property
    def neto(self):
        return self.sueldo_base + self.extras + self.bonos - self.deducciones - self.descuento_prestamo
