import re
from django.conf import settings
from django.db import models
from django.utils import timezone


class CategoriaInventario(models.Model):
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    color = models.CharField(max_length=7)  # hex color para UI
    icono = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Categoría de inventario'
        verbose_name_plural = 'Categorías de inventario'

    def __str__(self):
        return self.nombre


class Ubicacion(models.Model):
    class Nombre(models.TextChoices):
        ALACENA = 'alacena', 'Alacena'
        ALMACEN = 'almacen', 'Almacén'
        BODEGA_NUEVA = 'bodega_nueva', 'Bodega Nueva'
        GRANERO = 'granero', 'Granero'
        HANGAR = 'hangar', 'Hangar'
        OFICINA_CA = 'oficina_ca', 'Oficina CA'
        OFICINA_RESERVA = 'oficina_reserva', 'Oficina Reserva'
        TALLER = 'taller', 'Taller'
        PATIO_YARDA = 'patio_yarda', 'Patio/Yarda'

    # Cada ubicación tiene su propia serie de códigos (ej. AL-001, HNG-001). El código de un
    # producto ya no cambia de ubicación: no existen traslados entre ubicaciones.
    PREFIJOS = {
        'alacena': 'AL',
        'almacen': 'ALM',
        'bodega_nueva': 'BN',
        'granero': 'GR',
        'hangar': 'HNG',
        'oficina_ca': 'OC',
        'oficina_reserva': 'OR',
        'taller': 'TAL',
        'patio_yarda': 'PY',
    }

    nombre = models.CharField(max_length=20, choices=Nombre.choices, unique=True)
    descripcion = models.TextField(blank=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Ubicación'
        verbose_name_plural = 'Ubicaciones'

    def __str__(self):
        return self.get_nombre_display()

    @property
    def prefijo(self):
        return self.PREFIJOS.get(self.nombre)

    def siguiente_codigo(self):
        """Siguiente código libre de la serie de esta ubicación (ej. 'AL-004')."""
        patron = re.compile(rf'^{re.escape(self.prefijo)}-(\d+)$', re.IGNORECASE)
        mayor = 0
        for codigo in Producto.objects.filter(ubicacion=self).values_list('codigo', flat=True):
            match = patron.match(codigo.strip())
            if match:
                mayor = max(mayor, int(match.group(1)))
        return f'{self.prefijo}-{mayor + 1:03d}'

    def codigo_valido(self, codigo):
        return bool(self.prefijo) and bool(re.match(rf'^{re.escape(self.prefijo)}-\d{{3,}}$', codigo.strip()))


class GrupoMaterial(models.Model):
    nombre = models.CharField(max_length=100)
    ubicacion = models.ForeignKey(Ubicacion, on_delete=models.PROTECT, related_name='grupos_material')
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='grupos_material_creados')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Grupo de material'
        verbose_name_plural = 'Grupos de material'

    def __str__(self):
        return self.nombre


class PersonaReserva(models.Model):
    """Personal de la reserva que retira alimentos de la Alacena. No es un usuario del sistema:
    la mayoría no inicia sesión, solo hay que poder registrar quién sacó la comida."""

    nombre = models.CharField(max_length=100, unique=True)
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Persona de la reserva'
        verbose_name_plural = 'Personal de la reserva'

    def __str__(self):
        return self.nombre


# Categoría cuyos productos cuentan como comida del personal aunque no estén en la Alacena.
CATEGORIA_ALIMENTO_PERSONAL = 'Alimento de Personal'


class Producto(models.Model):
    class UnidadMedida(models.TextChoices):
        PIEZA = 'pieza', 'Pieza'
        SACO = 'saco', 'Saco'
        ROLLO = 'rollo', 'Rollo'
        LITRO = 'litro', 'Litro'
        METRO = 'metro', 'Metro'
        CAJA = 'caja', 'Caja'
        KILOGRAMO = 'kilogramo', 'Kilogramo'
        PAR = 'par', 'Par'
        JUEGO = 'juego', 'Juego'
        OTRO = 'otro', 'Otro'

    class Criticidad(models.TextChoices):
        ALTA = 'alta', 'Alta'
        MEDIA = 'media', 'Media'
        BAJA = 'baja', 'Baja'

    class ClaseABC(models.TextChoices):
        A = 'A', 'A'
        B = 'B', 'B'
        C = 'C', 'C'

    codigo = models.CharField(max_length=20, unique=True)
    descripcion = models.CharField(max_length=200)
    categoria = models.ForeignKey(CategoriaInventario, on_delete=models.PROTECT, related_name='productos')
    ubicacion = models.ForeignKey(Ubicacion, on_delete=models.PROTECT, related_name='productos')
    # Agrupación física opcional (ej. "Tornillos y tuercas" dentro de Hangar) con su propia
    # etiqueta QR — un producto está en un solo grupo a la vez, y el grupo solo puede contener
    # productos de la misma ubicación (ver GrupoMaterialSerializer.validate_producto_ids).
    grupo = models.ForeignKey(GrupoMaterial, null=True, blank=True, on_delete=models.SET_NULL, related_name='productos')
    unidad_medida = models.CharField(max_length=15, choices=UnidadMedida.choices, default=UnidadMedida.PIEZA)
    stock_actual = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    stock_minimo = models.DecimalField(max_digits=10, decimal_places=2, default=0, null=True, blank=True)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    criticidad = models.CharField(max_length=10, choices=Criticidad.choices, default=Criticidad.MEDIA)
    # Clasificación ABC Multicriterio (valor económico 40% + frecuencia de uso 40% + criticidad 20%).
    # Se persiste porque el recálculo es manual (botón), no se recalcula en cada GET.
    clase_abc = models.CharField(max_length=1, choices=ClaseABC.choices, null=True, blank=True)
    score_abc = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    clasificado_en = models.DateTimeField(null=True, blank=True)
    # Solo para productos del Taller: vehículos a los que sirve la pieza/refacción/herramienta. Vacío =
    # universal (sirve para cualquiera). Fuera del Taller siempre va vacío (ver ProductoSerializer).
    vehiculos = models.ManyToManyField('flota.Vehiculo', blank=True, related_name='piezas_taller')
    notas = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'Producto'
        verbose_name_plural = 'Productos'

    def __str__(self):
        return f'{self.codigo} — {self.descripcion}'

    @property
    def es_alimento_personal(self):
        """Comida del personal: todo lo de la Alacena o de la categoría 'Alimento de Personal'.
        Sus salidas piden tiempo de comida y quién la retiró, en vez de proyecto/destino."""
        return (
            self.ubicacion.nombre == Ubicacion.Nombre.ALACENA
            or self.categoria.nombre == CATEGORIA_ALIMENTO_PERSONAL
        )

    @property
    def en_stock_bajo(self):
        return self.stock_minimo is not None and self.stock_minimo > 0 and self.stock_actual <= self.stock_minimo


class MovimientoInventario(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = 'entrada', 'Entrada'
        SALIDA = 'salida', 'Salida'
        TRANSFERENCIA = 'transferencia', 'Transferencia'
        AJUSTE = 'ajuste', 'Ajuste'

    class TiempoComida(models.TextChoices):
        ALMUERZO = 'almuerzo', 'Almuerzo'
        COMIDA = 'comida', 'Comida'
        CENA = 'cena', 'Cena'

    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='movimientos')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    stock_anterior = models.DecimalField(max_digits=10, decimal_places=2)
    stock_resultante = models.DecimalField(max_digits=10, decimal_places=2)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='movimientos_inventario'
    )
    uso_descripcion = models.TextField(blank=True)  # "¿Para qué se usó?"
    vehiculo_codigo = models.CharField(max_length=150, blank=True)  # legacy: copia legible del vehiculo FK
    vehiculo = models.ForeignKey(
        'flota.Vehiculo',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='movimientos_combustible',
    )  # obligatorio (junto con 'generador') cuando producto.categoria == 'Combustibles' y tipo == 'salida'
    generador = models.ForeignKey(
        'hidraulica.Generador',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='movimientos_combustible',
    )  # alternativa a 'vehiculo' para salidas de combustible que cargan un generador fijo (ej. Generador Azul)
    proyecto_referencia = models.CharField(max_length=200, blank=True)
    # Solo en salidas de alimentos del personal (ver Producto.es_alimento_personal).
    tiempo_comida = models.CharField(max_length=10, choices=TiempoComida.choices, blank=True)
    retirado_por = models.ForeignKey(
        PersonaReserva, null=True, blank=True, on_delete=models.PROTECT, related_name='retiros',
    )
    solicitud = models.ForeignKey(
        'SolicitudMaterial',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimientos_entrada',
    )  # liga la entrada a la adquisición que la originó (Yajaira "da entrada" desde ahí)
    fecha_movimiento = models.DateField(default=timezone.localdate)
    fecha_hora_registro = models.DateTimeField(auto_now_add=True)
    validado = models.BooleanField(default=False)
    validado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimientos_validados',
    )
    rechazado = models.BooleanField(default=False)
    notas = models.TextField(blank=True)
    foto_evidencia = models.ImageField(upload_to='inventario/%Y/%m/', null=True, blank=True)

    class ResguardoResolucion(models.TextChoices):
        USADO = 'usado', 'Se usó por completo'
        REGRESADO = 'regresado', 'Regresó a inventario'

    # Salida que no se consume el mismo día — se queda en un vehículo o lugar para seguir
    # operando al día siguiente. El stock ya bajó al registrar la salida (sigue siendo verdad
    # que no está en su ubicación de catálogo); esto solo deja un rastro visible hasta que
    # alguien confirma qué pasó con el material (ver CerrarResguardoSerializer).
    en_resguardo = models.BooleanField(default=False)
    resguardo_lugar = models.CharField(max_length=200, blank=True)
    resguardo_cerrado = models.BooleanField(default=False)
    resguardo_resolucion = models.CharField(
        max_length=15, choices=ResguardoResolucion.choices, null=True, blank=True,
    )
    resguardo_cerrado_en = models.DateTimeField(null=True, blank=True)
    resguardo_cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='resguardos_cerrados',
    )

    class Meta:
        ordering = ['-fecha_hora_registro']
        verbose_name = 'Movimiento de inventario'
        verbose_name_plural = 'Movimientos de inventario'

    def __str__(self):
        return f'{self.get_tipo_display()} — {self.producto.codigo} ({self.cantidad})'


class SolicitudMaterial(models.Model):
    class Area(models.TextChoices):
        CAMPO = 'campo', 'Campo'
        HIDRAULICA = 'hidraulica', 'Hidráulica'
        CONSTRUCCION = 'construccion', 'Construcción'
        GANADO = 'ganado', 'Ganado'
        FLOTA = 'flota', 'Flota'
        ADMINISTRACION = 'administracion', 'Administración'
        OTRO = 'otro', 'Otro'

    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        ENVIADA = 'enviada', 'Enviada'
        AUTORIZADA = 'autorizada', 'Autorizada'
        RECHAZADA = 'rechazada', 'Rechazada'
        EN_COMPRA = 'en_compra', 'En compra'
        ENVIADA_RANCHO = 'enviada_rancho', 'Enviada al rancho'
        RECIBIDA_PARCIAL = 'recibida_parcial', 'Recibida parcial'
        RECIBIDA_COMPLETA = 'recibida_completa', 'Recibida completa'

    folio = models.CharField(max_length=20, unique=True, blank=True)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='solicitudes')
    area = models.CharField(max_length=20, choices=Area.choices)
    descripcion_necesidad = models.TextField()
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.BORRADOR)
    autorizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='solicitudes_autorizadas'
    )
    autorizado_en = models.DateTimeField(null=True, blank=True)
    notas_autorizacion = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='solicitudes_creadas'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Solicitud de material'
        verbose_name_plural = 'Solicitudes de material'

    def __str__(self):
        return f'{self.folio} — {self.get_area_display()}'

    def save(self, *args, **kwargs):
        if not self.folio:
            year = timezone.localdate().year
            prefix = f'SM-{year}-'
            ultimo = (
                SolicitudMaterial.objects.filter(folio__startswith=prefix).order_by('-folio').first()
            )
            siguiente = int(ultimo.folio.rsplit('-', 1)[-1]) + 1 if ultimo else 1
            self.folio = f'{prefix}{siguiente:03d}'
        super().save(*args, **kwargs)


class ItemSolicitud(models.Model):
    solicitud = models.ForeignKey(SolicitudMaterial, on_delete=models.CASCADE, related_name='items')
    producto = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.PROTECT, related_name='items_solicitados')
    descripcion_libre = models.CharField(max_length=200, blank=True)
    cantidad_solicitada = models.DecimalField(max_digits=10, decimal_places=2)
    cantidad_enviada = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    cantidad_recibida = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    unidad = models.CharField(max_length=30, blank=True)
    notas = models.TextField(blank=True)
    es_producto_nuevo = models.BooleanField(default=False)

    class Meta:
        ordering = ['id']
        verbose_name = 'Ítem de solicitud'
        verbose_name_plural = 'Ítems de solicitud'

    def __str__(self):
        nombre = self.producto.descripcion if self.producto else self.descripcion_libre
        return f'{nombre} x{self.cantidad_solicitada}'


class EnvioMaterial(models.Model):
    class Estado(models.TextChoices):
        EN_TRANSITO = 'en_transito', 'En tránsito'
        ENTREGADO = 'entregado', 'Entregado'
        ENTREGADO_PARCIAL = 'entregado_parcial', 'Entregado parcial'

    solicitud = models.ForeignKey(SolicitudMaterial, on_delete=models.CASCADE, related_name='envios')
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='envios_realizados'
    )
    fecha_envio = models.DateField(default=timezone.localdate)
    hora_envio = models.TimeField(null=True, blank=True)
    vehiculo = models.CharField(max_length=100, blank=True)
    notas_envio = models.TextField(blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.EN_TRANSITO)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Envío de material'
        verbose_name_plural = 'Envíos de material'

    def __str__(self):
        return f'Envío {self.solicitud.folio} — {self.get_estado_display()}'


class FotoEnvio(models.Model):
    class Momento(models.TextChoices):
        SALIDA = 'salida', 'Salida'
        LLEGADA = 'llegada', 'Llegada'

    envio = models.ForeignKey(EnvioMaterial, on_delete=models.CASCADE, related_name='fotos')
    foto = models.ImageField(upload_to='inventario/envios/%Y/%m/')
    descripcion = models.CharField(max_length=200, blank=True)
    momento = models.CharField(max_length=10, choices=Momento.choices)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Foto de envío'
        verbose_name_plural = 'Fotos de envío'

    def __str__(self):
        return f'Foto {self.get_momento_display()} — envío #{self.envio_id}'


class RecepcionMaterial(models.Model):
    class EstadoGeneral(models.TextChoices):
        COMPLETO = 'completo', 'Completo'
        PARCIAL = 'parcial', 'Parcial'
        CON_DANIOS = 'con_danios', 'Con daños'

    envio = models.ForeignKey(EnvioMaterial, on_delete=models.CASCADE, related_name='recepciones')
    recibido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='recepciones_realizadas'
    )
    fecha_recepcion = models.DateField(default=timezone.localdate)
    hora_recepcion = models.TimeField(null=True, blank=True)
    estado_general = models.CharField(max_length=15, choices=EstadoGeneral.choices)
    # null = recepción registrada antes de preguntar esto. La Yarda (patio_yarda) ahora es el
    # punto físico de recepción de material, así que Campo confirma si ya lo dejó ahí.
    en_yarda = models.BooleanField(null=True, blank=True)
    notas = models.TextField(blank=True)
    # Nota de voz general de la recepción (opcional) — la gente de campo suele reportar
    # mejor hablando que escribiendo, igual que los audios de checklist de Flota.
    audio = models.FileField(upload_to='inventario/recepciones/audios/%Y/%m/', null=True, blank=True)
    # Lo que reporta Campo no mueve el stock solo: Yajaira revisa fotos/audio/cantidades contra
    # la compra y da clic en "Dar entrada" — ese es el momento en que se genera el
    # MovimientoInventario real y sube el stock (ver DarEntradaRecepcionView).
    entrada_confirmada = models.BooleanField(default=False)
    entrada_confirmada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='entradas_confirmadas',
    )
    entrada_confirmada_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Recepción de material'
        verbose_name_plural = 'Recepciones de material'

    def __str__(self):
        return f'Recepción {self.get_estado_general_display()} — envío #{self.envio_id}'

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.recibido_por_id and self.envio_id and self.recibido_por_id == self.envio.enviado_por_id:
            raise ValidationError('Quien recibe el material debe ser distinto de quien lo envió.')


class ItemRecepcion(models.Model):
    class EstadoItem(models.TextChoices):
        OK = 'ok', 'OK'
        DANIADO = 'daniado', 'Dañado'
        FALTANTE = 'faltante', 'Faltante'

    recepcion = models.ForeignKey(RecepcionMaterial, on_delete=models.CASCADE, related_name='items')
    item_solicitud = models.ForeignKey(ItemSolicitud, on_delete=models.PROTECT, related_name='recepciones')
    cantidad_recibida = models.DecimalField(max_digits=10, decimal_places=2)
    estado_item = models.CharField(max_length=10, choices=EstadoItem.choices)
    notas = models.TextField(blank=True)
    foto = models.ImageField(upload_to='inventario/recepciones/%Y/%m/', null=True, blank=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'Ítem de recepción'
        verbose_name_plural = 'Ítems de recepción'

    def __str__(self):
        return f'{self.item_solicitud} — {self.get_estado_item_display()}'


class ReporteFaltanteDanio(models.Model):
    class Tipo(models.TextChoices):
        FALTANTE = 'faltante', 'Faltante'
        DANIO = 'danio', 'Daño'
        IRREGULARIDAD = 'irregularidad', 'Irregularidad'

    class Estado(models.TextChoices):
        ABIERTO = 'abierto', 'Abierto'
        EN_SEGUIMIENTO = 'en_seguimiento', 'En seguimiento'
        RESUELTO = 'resuelto', 'Resuelto'

    producto = models.ForeignKey(
        Producto, null=True, blank=True, on_delete=models.SET_NULL, related_name='reportes_faltante_danio'
    )
    descripcion = models.TextField()
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    reportado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='reportes_faltante_danio'
    )
    ubicacion = models.ForeignKey(Ubicacion, null=True, blank=True, on_delete=models.SET_NULL)
    foto = models.ImageField(upload_to='inventario/reportes/%Y/%m/', null=True, blank=True)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.ABIERTO)
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reportes_resueltos',
    )
    resuelto_en = models.DateTimeField(null=True, blank=True)
    notas_resolucion = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Reporte de faltante o daño'
        verbose_name_plural = 'Reportes de faltantes y daños'

    def __str__(self):
        return f'{self.get_tipo_display()} — {self.descripcion[:40]}'


class Compra(models.Model):
    # Una Compra viene exactamente de uno de dos orígenes: el flujo completo de Adquisiciones
    # (solicitud) o una entrada directa registrada desde "+ Movimiento" (movimiento) — ver
    # RegistrarCompraView y MovimientoInventarioSerializer.create() respectivamente.
    solicitud = models.OneToOneField(
        SolicitudMaterial, null=True, blank=True, on_delete=models.PROTECT, related_name='compra'
    )
    movimiento = models.OneToOneField(
        MovimientoInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='compra'
    )
    proveedor_ref = models.ForeignKey(
        'proveedores.Proveedor', null=True, blank=True, on_delete=models.SET_NULL, related_name='compras_inventario'
    )
    proveedor = models.CharField(max_length=200, blank=True)  # nombre libre si no está en el catálogo
    comprado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='compras_realizadas'
    )  # quien hizo la compra en campo (casi siempre Erik), no necesariamente quien la captura
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='compras_registradas'
    )
    monto_total = models.DecimalField(max_digits=10, decimal_places=2)
    foto_factura = models.ImageField(upload_to='inventario/compras/%Y/%m/')
    notas = models.TextField(blank=True)
    fecha_compra = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Compra'
        verbose_name_plural = 'Compras'
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(solicitud__isnull=False, movimiento__isnull=True)
                    | models.Q(solicitud__isnull=True, movimiento__isnull=False)
                ),
                name='compra_de_solicitud_xor_movimiento',
            ),
        ]

    def __str__(self):
        origen = self.solicitud.folio if self.solicitud_id else f'movimiento #{self.movimiento_id}'
        return f'Compra {origen} — ${self.monto_total}'


class RelacionCompras(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        ENVIADA = 'enviada', 'Enviada'

    folio = models.CharField(max_length=20, unique=True, blank=True)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    compras = models.ManyToManyField(Compra, related_name='relaciones', blank=True)
    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='relaciones_compras_generadas'
    )
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    enviada_en = models.DateTimeField(null=True, blank=True)
    notas = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Relación de compras'
        verbose_name_plural = 'Relaciones de compras'

    def __str__(self):
        return f'{self.folio} — {self.get_estado_display()}'

    def save(self, *args, **kwargs):
        if not self.folio:
            year = timezone.localdate().year
            prefix = f'RC-{year}-'
            ultima = RelacionCompras.objects.filter(folio__startswith=prefix).order_by('-folio').first()
            siguiente = int(ultima.folio.rsplit('-', 1)[-1]) + 1 if ultima else 1
            self.folio = f'{prefix}{siguiente:03d}'
        super().save(*args, **kwargs)

    @property
    def monto_total(self):
        return self.compras.aggregate(total=models.Sum('monto_total'))['total'] or 0
