from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Vehiculo(models.Model):
    """Vehículo de la flota — el checklist aplica igual para todos los tipos."""

    class Tipo(models.TextChoices):
        CAMIONETA = 'camioneta', 'Camioneta'
        CAMION = 'camion', 'Camión'
        MOTO = 'moto', 'Moto'
        CUATRIMOTO = 'cuatrimoto', 'Cuatrimoto'
        UTV = 'utv', 'UTV'
        POLARIS = 'polaris', 'Polaris'
        CAN_AM = 'can_am', 'CAN AM'
        REMOLQUE = 'remolque', 'Remolque'
        TRAILA = 'traila', 'Traila'
        MAQUINARIA = 'maquinaria', 'Maquinaria'
        PLATAFORMA = 'plataforma', 'Plataforma'
        VAN = 'van', 'Van'
        OTRO = 'otro', 'Otro'

    class Estado(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        EN_TALLER = 'en_taller', 'En taller'
        DE_BAJA = 'de_baja', 'De baja'

    # Polaris, CAN-AM y cuatrimotos (las "motos" reales de la reserva: Moto azul,
    # Moto roja) llevan horómetro en vez de kilometraje — el resto de la flota
    # lleva kilometraje. Se usa para el cambio de aceite y para etiquetar el dato
    # que se guarda en `kilometraje_actual` (mismo campo, unidad distinta).
    TIPOS_HORAS = (Tipo.POLARIS, Tipo.CAN_AM, Tipo.CUATRIMOTO)

    equipo = models.CharField(max_length=150, blank=True)
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    marca = models.CharField(max_length=100)
    modelo = models.CharField(max_length=100)
    anio = models.IntegerField(null=True, blank=True)
    color = models.CharField(max_length=50)
    placas = models.CharField(max_length=20, blank=True)
    numero_serie = models.CharField(max_length=50, blank=True)
    kilometraje_actual = models.DecimalField(max_digits=10, decimal_places=2)
    uso_asignacion = models.CharField(max_length=200, blank=True)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.ACTIVO)
    fecha_vencimiento_tenencia = models.DateField(null=True, blank=True)
    fecha_vencimiento_placas = models.DateField(null=True, blank=True)
    foto = models.ImageField(upload_to='flota/vehiculos/', null=True, blank=True)
    notas = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Vehículo'
        verbose_name_plural = 'Vehículos'

    def __str__(self):
        return f'{self.nombre} — {self.marca} {self.modelo} ({self.anio})'

    @property
    def unidad_medicion(self):
        return 'hrs' if self.tipo in self.TIPOS_HORAS else 'km'


class ChecklistVehiculo(models.Model):
    """Checklist de salida o llegada — el responsable es quien usó el vehículo.

    Cada ítem aplicable requiere una foto de evidencia (FotoChecklist.item) — el ítem
    solo cuenta como verificado si tiene su foto adjunta.
    """

    class TipoReporte(models.TextChoices):
        SALIDA = 'salida', 'Salida'
        LLEGADA = 'llegada', 'Llegada'

    # CAN-AM, Polaris y cuatrimotos: se registran en horas (horómetro) en vez de km,
    # llevan traila al campo y no reportan aceite de transmisión.
    TIPOS_OFF_ROAD = (Vehiculo.Tipo.CAN_AM, Vehiculo.Tipo.POLARIS, Vehiculo.Tipo.CUATRIMOTO)

    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.PROTECT, related_name='checklists')
    tipo_reporte = models.CharField(max_length=10, choices=TipoReporte.choices)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='checklists_flota'
    )
    fecha_hora = models.DateTimeField(default=timezone.now)
    km_reporte = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
    )  # km u horas, según tipo de vehículo — informativo, se registra por foto
    nivel_combustible = models.IntegerField(null=True, blank=True)  # se registra por foto, ya no se elige

    # Ítems del checklist — cada uno requiere foto de evidencia (ver FotoChecklist.item)
    estado_fisico = models.BooleanField(default=False)  # salida y llegada — 4 costados + interior opcional
    lavado = models.BooleanField(default=False)  # solo llegada
    soplado_filtro_aire = models.BooleanField(default=False)  # solo salida, vehículos off-road
    anticongelante = models.BooleanField(default=False)  # solo salida
    nivel_aceite_motor = models.BooleanField(default=False)  # solo salida
    nivel_aceite_transmision = models.BooleanField(default=False)  # solo salida, vehículos no off-road
    carga_traila = models.BooleanField(default=False)  # salida y llegada, solo vehículos off-road
    traila = models.ForeignKey(
        Vehiculo,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='checklists_traila',
        limit_choices_to={'tipo': Vehiculo.Tipo.TRAILA},
    )  # solo trailas 4x5 — motos/CAN-AM/Polaris no pueden jalar otro tamaño

    # Checklist de la traila misma (cuando la traila es el vehículo del checklist) —
    # no tiene motor, combustible ni odómetro, así que solo aplican estos 3 + presión de llantas.
    limpieza = models.BooleanField(default=False)
    sin_herramientas = models.BooleanField(default=False)
    sin_carga = models.BooleanField(default=False)

    # Ítems de la traila cuando se está registrando como PARTE del checklist de la
    # moto/cuatrimoto que la jala (unificación moto+traila). Es la misma triada que
    # arriba pero con prefijo `traila_` para que convivan en el mismo modelo sin
    # colisionar con los flags que se usan cuando el vehículo del checklist ES la
    # traila. El serializer los expone como un solo grupo de 3 ítems al frontend.
    traila_limpieza = models.BooleanField(default=False)
    traila_sin_herramientas = models.BooleanField(default=False)
    traila_sin_carga = models.BooleanField(default=False)

    # Incidencias — texto libre + foto (item='incidencia_previa' o 'incidencia_nueva').
    # SALIDA: el usuario reporta daños preexistentes para deslindarse ("ya lo entregué así").
    # LLEGADA: el usuario reporta daños nuevos/choques ocurridos durante el uso.
    incidencia_previa = models.TextField(blank=True)  # solo en salida
    incidencia_nueva = models.TextField(blank=True)  # solo en llegada

    # Proyecto al que se vincula el checklist — OBLIGATORIO en salidas, opcional en
    # llegadas (la llegada queda vinculada a su salida y, por transitividad, al
    # mismo proyecto que la salida). Es texto libre por ahora; cuando exista el
    # Módulo 12 (Proyectos / Erik) se reemplaza por FK.
    proyecto = models.CharField(max_length=200, blank=True, null=True)

    # Llega → cierra una salida del mismo vehículo y mismo día. Solo aplica en llegadas
    # (validado en el serializer). Una salida solo puede tener una llegada vinculada.
    salida_relacionada = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='llegadas',
        limit_choices_to={'tipo_reporte': 'salida'},
    )

    observaciones = models.TextField(blank=True)
    validado = models.BooleanField(default=False)
    validado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='checklists_validados',
    )
    validado_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_hora']
        verbose_name = 'Checklist de vehículo'
        verbose_name_plural = 'Checklists de vehículos'
        constraints = [
            models.UniqueConstraint(
                fields=['salida_relacionada'],
                condition=Q(salida_relacionada__isnull=False),
                name='uniq_llegada_por_salida',
            ),
        ]

    def __str__(self):
        nombre = self.responsable.get_full_name() or self.responsable.username
        return f'{self.vehiculo.nombre} — {self.get_tipo_reporte_display()} ({nombre}, {self.fecha_hora:%Y-%m-%d})'

    def _es_off_road(self):
        return bool(self.vehiculo_id and self.vehiculo.tipo in self.TIPOS_OFF_ROAD)

    def _es_traila(self):
        return bool(self.vehiculo_id and self.vehiculo.tipo == Vehiculo.Tipo.TRAILA)

    # Las "motos" reales de la reserva están dadas de alta como tipo cuatrimoto (ej.
    # "Moto roja", "Moto azul") y sí llevan horómetro (ver Vehiculo.TIPOS_HORAS) —
    # solo el tipo "moto" (motocicleta de calle, sin uso actual en la flota) queda
    # sin ningún registro de kilometraje/horómetro.
    TIPOS_SIN_KILOMETRAJE = (Vehiculo.Tipo.MOTO,)

    def _sin_kilometraje(self):
        return bool(self.vehiculo_id and self.vehiculo.tipo in self.TIPOS_SIN_KILOMETRAJE)

    def items_aplicables(self):
        if self._es_traila():
            return ['limpieza', 'sin_herramientas', 'sin_carga']

        off_road = self._es_off_road()
        sin_kilometraje = self._sin_kilometraje()
        lleva_traila = bool(self.traila_id)

        if self.tipo_reporte == self.TipoReporte.LLEGADA:
            items = ['estado_fisico', 'lavado']
            if not sin_kilometraje:
                items.append('kilometraje')
            if off_road:
                items.append('carga_traila')
            # Unificación moto+traila: si jaló traila, los 3 ítems de la traila
            # también cuentan como parte de este mismo checklist (salida y llegada).
            if lleva_traila:
                items += ['traila_limpieza', 'traila_sin_herramientas', 'traila_sin_carga']
            return items

        items = ['estado_fisico', 'nivel_aceite_motor', 'anticongelante']
        if not sin_kilometraje:
            items.append('kilometraje')
        if off_road:
            items += ['soplado_filtro_aire', 'carga_traila']
        else:
            items.append('nivel_aceite_transmision')
        # Unificación moto+traila: la traila se revisa junto con la moto tanto al
        # sacar como al regresar.
        if lleva_traila:
            items += ['traila_limpieza', 'traila_sin_herramientas', 'traila_sin_carga']
        return items

    def items_verificados(self):
        verificados = 0
        for campo in self.items_aplicables():
            if campo == 'kilometraje':
                verificados += 1 if self.pk and self.fotos.filter(item='kilometraje').exists() else 0
            elif campo in ('traila_limpieza', 'traila_sin_herramientas', 'traila_sin_carga'):
                # Los ítems de la traila requieren foto por separado (item='traila_*').
                foto_item = campo.replace('traila_', 'traila_')  # mismo nombre
                verificados += 1 if self.pk and self.fotos.filter(item=foto_item).exists() else 0
            else:
                verificados += 1 if getattr(self, campo) else 0
        return verificados

    def total_items(self):
        return len(self.items_aplicables())


class AdvertenciaChecklist(models.Model):
    """Advertencia que administrador/superadmin deja al responsable sobre un checklist.

    El checklist siempre se valida — la advertencia es independiente y no bloquea nada,
    solo queda registrada para dar seguimiento al conductor.
    """

    checklist = models.ForeignKey(ChecklistVehiculo, on_delete=models.CASCADE, related_name='advertencias')
    motivo = models.TextField()
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='advertencias_creadas'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Advertencia de checklist'
        verbose_name_plural = 'Advertencias de checklist'

    def __str__(self):
        return f'Advertencia — {self.checklist} ({self.creada_por})'


class FotoChecklist(models.Model):
    class Item(models.TextChoices):
        KILOMETRAJE = 'kilometraje', 'Kilometraje / horómetro'
        GASOLINA = 'gasolina', 'Gasolina (foto del tablero)'
        # Foto única del tablero: incluye kilometraje/horas + nivel de gasolina.
        # En llegadas es la única obligatoria del tablero; en salidas se mantiene
        # también el slot individual de kilometraje (cuando aplica) para conservar
        # las fotos históricas con item=`kilometraje`.
        TABLERO = 'tablero', 'Tablero (kilometraje + gasolina)'
        ESTADO_FISICO_DERECHO = 'estado_fisico_derecho', 'Estado físico — costado derecho'
        ESTADO_FISICO_IZQUIERDO = 'estado_fisico_izquierdo', 'Estado físico — costado izquierdo'
        ESTADO_FISICO_FRENTE = 'estado_fisico_frente', 'Estado físico — frente'
        ESTADO_FISICO_TRASERO = 'estado_fisico_trasero', 'Estado físico — trasero'
        ESTADO_FISICO_INTERIOR = 'estado_fisico_interior', 'Estado físico — interior'
        LAVADO = 'lavado', 'Lavado'
        SOPLADO_FILTRO_AIRE = 'soplado_filtro_aire', 'Sopleteo de filtro de aire'
        PRESION_LLANTAS = 'presion_llantas', 'Presión de llantas'
        ANTICONGELANTE = 'anticongelante', 'Anticongelante'
        NIVEL_ACEITE_MOTOR = 'nivel_aceite_motor', 'Nivel de aceite motor'
        NIVEL_ACEITE_TRANSMISION = 'nivel_aceite_transmision', 'Nivel de aceite transmisión'
        CARGA_TRAILA = 'carga_traila', 'Carga de la traila'
        LIMPIEZA = 'limpieza', 'Limpieza'
        SIN_HERRAMIENTAS = 'sin_herramientas', 'Sin herramientas'
        SIN_CARGA = 'sin_carga', 'Sin carga'
        INCIDENCIA_PREVIA = 'incidencia_previa', 'Incidencia previa (daño reportado al sacar el vehículo)'
        INCIDENCIA_NUEVA = 'incidencia_nueva', 'Incidencia nueva (daño reportado al regresar el vehículo)'
        GENERAL = '', 'General'

    checklist = models.ForeignKey(ChecklistVehiculo, on_delete=models.CASCADE, related_name='fotos')
    item = models.CharField(max_length=25, choices=Item.choices, blank=True)
    foto = models.ImageField(upload_to='flota/checklists/%Y/%m/')
    descripcion = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Foto de checklist'
        verbose_name_plural = 'Fotos de checklist'

    def __str__(self):
        return f'Foto — {self.checklist}'


class MantenimientoTraila(models.Model):
    """Mantenimiento de una traila — mismo esquema que el checklist pero solo con
    fotos de evidencia y el responsable (quien hizo/registró el mantenimiento)."""

    vehiculo = models.ForeignKey(
        Vehiculo,
        on_delete=models.PROTECT,
        related_name='mantenimientos',
        limit_choices_to={'tipo': Vehiculo.Tipo.TRAILA},
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='mantenimientos_traila'
    )
    fecha_hora = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_hora']
        verbose_name = 'Mantenimiento de traila'
        verbose_name_plural = 'Mantenimientos de trailas'

    def __str__(self):
        return f'Mantenimiento — {self.vehiculo.nombre} ({self.fecha_hora:%Y-%m-%d})'


class FotoMantenimiento(models.Model):
    mantenimiento = models.ForeignKey(MantenimientoTraila, on_delete=models.CASCADE, related_name='fotos')
    foto = models.ImageField(upload_to='flota/mantenimientos/%Y/%m/')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Foto de mantenimiento'
        verbose_name_plural = 'Fotos de mantenimiento'

    def __str__(self):
        return f'Foto — {self.mantenimiento}'


class AudioChecklist(models.Model):
    """Nota de voz estilo WhatsApp adjunta a un checklist.

    Los usuarios en campo muchas veces reportan mejor hablando que escribiendo;
    este modelo guarda audios cortos (≤ ~2 min) que quedan anexos al checklist
    para que Abigail o Erik los puedan reproducir al revisar.
    """

    checklist = models.ForeignKey(ChecklistVehiculo, on_delete=models.CASCADE, related_name='audios')
    audio = models.FileField(upload_to='flota/audios/%Y/%m/')
    duracion_segundos = models.PositiveSmallIntegerField(default=0)
    descripcion = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Audio de checklist'
        verbose_name_plural = 'Audios de checklist'

    def __str__(self):
        return f'Audio ({self.duracion_segundos}s) — {self.checklist}'


class AlertaFlota(models.Model):
    class Tipo(models.TextChoices):
        CAMBIO_ACEITE = 'cambio_aceite', 'Cambio de aceite'
        CALIBRACION_LLANTAS = 'calibracion_llantas', 'Calibración de llantas'
        VENCIMIENTO_TENENCIA = 'vencimiento_tenencia', 'Vencimiento de tenencia'
        VENCIMIENTO_PLACAS = 'vencimiento_placas', 'Vencimiento de placas'
        MANTENIMIENTO_GENERAL = 'mantenimiento_general', 'Mantenimiento general'

    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='alertas')
    tipo = models.CharField(max_length=25, choices=Tipo.choices)
    descripcion = models.TextField()
    km_alerta = models.IntegerField(null=True, blank=True)
    fecha_alerta = models.DateField(null=True, blank=True)
    activa = models.BooleanField(default=True)
    resuelta = models.BooleanField(default=False)
    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='alertas_flota_resueltas',
    )
    resuelta_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Alerta de flota'
        verbose_name_plural = 'Alertas de flota'

    def __str__(self):
        return f'{self.vehiculo.nombre} — {self.get_tipo_display()}'


class CambioAceite(models.Model):
    """Bitácora manual de cambios de aceite — reemplaza el reporte que antes se

    llevaba por WhatsApp/Excel. Celery usa el último registro con
    estado=REALIZADO de cada vehículo como base para calcular la siguiente
    alerta de cambio de aceite (ver flota/tasks.py).
    """

    class Estado(models.TextChoices):
        REALIZADO = 'realizado', 'Realizado'
        PENDIENTE = 'pendiente', 'Pendiente'
        EN_REPARACION = 'en_reparacion', 'En reparación'

    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='cambios_aceite')
    fecha = models.DateField(default=timezone.now)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.REALIZADO)
    km_horas = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
    )  # kilometraje u horas del vehículo al momento del registro, según Vehiculo.TIPOS_HORAS
    observaciones = models.TextField(blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cambios_aceite_registrados'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-created_at']
        verbose_name = 'Cambio de aceite'
        verbose_name_plural = 'Cambios de aceite'

    def __str__(self):
        return f'{self.vehiculo.nombre} — {self.get_estado_display()} ({self.fecha:%Y-%m-%d})'

    @property
    def unidad(self):
        return self.vehiculo.unidad_medicion


class MovimientoVehiculo(models.Model):
    """Registro de mantenimiento de un vehículo (antes "movimientos de mantenimiento")."""

    vehiculo = models.ForeignKey(Vehiculo, on_delete=models.CASCADE, related_name='movimientos')
    fecha = models.DateField(default=timezone.localdate)
    concepto = models.CharField(max_length=200)  # a qué se le dio mantenimiento
    solicitado_por = models.CharField(max_length=150)
    motivo = models.TextField()
    uso_piezas = models.BooleanField(default=False)  # antes `requirio_compra`; las piezas se ligan a Inventario/Taller
    class TipoMantenimiento(models.TextChoices):
        INTERNO = 'interno', 'Interno'
        EXTERNO = 'externo', 'Externo'

    # Externo = lo hizo un taller o mecánico del catálogo de Proveedores y tiene costo; interno = lo hizo el personal.
    tipo_mantenimiento = models.CharField(max_length=10, choices=TipoMantenimiento.choices, default=TipoMantenimiento.INTERNO)
    # Gasto del mantenimiento externo (taller, mecánico, refacciones). Con `factura` se puede jalar a Facturación.
    costo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    proveedor = models.ForeignKey(
        'proveedores.Proveedor', null=True, blank=True, on_delete=models.SET_NULL, related_name='mantenimientos_flota',
    )
    factura = models.FileField(upload_to='flota/mantenimientos/%Y/%m/', null=True, blank=True)
    piezas = models.TextField(blank=True)  # texto libre LEGADO de registros anteriores; ya no se captura
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='movimientos_vehiculo_registrados'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-created_at']
        verbose_name = 'Registro de mantenimiento'
        verbose_name_plural = 'Registros de mantenimiento'

    def __str__(self):
        return f'{self.vehiculo.nombre} — {self.concepto} ({self.fecha:%Y-%m-%d})'


class PiezaMantenimiento(models.Model):
    """Pieza del Taller (Inventario) usada en un registro de mantenimiento. Cada una descuenta stock
    mediante una salida de Inventario, que queda ligada aquí."""

    movimiento = models.ForeignKey(MovimientoVehiculo, on_delete=models.CASCADE, related_name='piezas_usadas')
    producto = models.ForeignKey('inventario.Producto', on_delete=models.PROTECT, related_name='usos_mantenimiento')
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    movimiento_inventario = models.OneToOneField(
        'inventario.MovimientoInventario', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='pieza_mantenimiento',
    )

    class Meta:
        verbose_name = 'Pieza de mantenimiento'
        verbose_name_plural = 'Piezas de mantenimiento'
        constraints = [models.UniqueConstraint(fields=['movimiento', 'producto'], name='una_linea_por_producto_y_registro')]
