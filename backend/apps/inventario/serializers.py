from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from apps.flota.models import Vehiculo
from apps.hidraulica.models import Generador
from apps.proveedores.serializers import ProveedorSerializer

from .models import (
    CategoriaInventario,
    Compra,
    EnvioMaterial,
    FotoEnvio,
    GrupoMaterial,
    ItemRecepcion,
    ItemSolicitud,
    MovimientoInventario,
    PersonaReserva,
    Producto,
    RecepcionMaterial,
    RelacionCompras,
    ReporteFaltanteDanio,
    SolicitudMaterial,
    Ubicacion,
)
from .permissions import ROLES_CAMBIAN_FECHA

User = get_user_model()

# Nombre canónico de la categoría que agrupa gasolina/diésel. Las salidas de estos
# productos requieren un vehiculo FK (de flota.Vehiculo) — ver MovimientoInventarioSerializer.validate.
CATEGORIA_COMBUSTIBLES = 'Combustibles'


class UsuarioResumenSerializer(serializers.ModelSerializer):
    nombre = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'username', 'nombre', 'rol')

    def get_nombre(self, obj):
        return obj.get_full_name() or obj.username


class CategoriaInventarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriaInventario
        fields = ('id', 'nombre', 'descripcion', 'color', 'icono', 'created_at')
        read_only_fields = ('id', 'created_at')


class UbicacionSerializer(serializers.ModelSerializer):
    nombre_display = serializers.CharField(source='get_nombre_display', read_only=True)

    class Meta:
        model = Ubicacion
        fields = ('id', 'nombre', 'nombre_display', 'descripcion')
        read_only_fields = ('id',)


class GeneradorResumenSerializer(serializers.ModelSerializer):
    """Vista mínima del generador (de Hidráulica) para poblar el selector de destino en
    salidas de combustible — Inventario no necesita (ni tiene permiso para ver) horas de
    operación ni alertas de mantenimiento, solo el nombre para elegirlo."""

    nombre_display = serializers.CharField(source='get_nombre_display', read_only=True)

    class Meta:
        model = Generador
        fields = ('id', 'nombre', 'nombre_display')


class GrupoMaterialResumenSerializer(serializers.ModelSerializer):
    """Vista mínima del grupo para anidar en ProductoSerializer — la lista completa de
    productos del grupo se consulta aparte en GrupoMaterialSerializer para no duplicar
    la carga de datos cada vez que se lista un producto."""

    class Meta:
        model = GrupoMaterial
        fields = ('id', 'nombre')


class PersonaReservaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PersonaReserva
        fields = ('id', 'nombre', 'activo')
        read_only_fields = ('id',)
        extra_kwargs = {'nombre': {'validators': []}}

    def validate_nombre(self, value):
        value = ' '.join(value.split())
        existentes = PersonaReserva.objects.filter(nombre__iexact=value)
        if self.instance is not None:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError(f'{value} ya está dado de alta.')
        return value


def mensaje_codigo_duplicado(producto):
    ubicacion = producto.ubicacion.get_nombre_display()
    if producto.activo:
        return (
            f'El código {producto.codigo} ya lo tiene "{producto.descripcion}", '
            f'que está activo en {ubicacion}.'
        )
    return (
        f'El código {producto.codigo} pertenece a "{producto.descripcion}", que fue dado de baja '
        f'(estaba en {ubicacion}). Puedes reactivarlo o usar otro código.'
    )


class ProductoSerializer(serializers.ModelSerializer):
    categoria_detalle = CategoriaInventarioSerializer(source='categoria', read_only=True)
    ubicacion_detalle = UbicacionSerializer(source='ubicacion', read_only=True)
    grupo_detalle = GrupoMaterialResumenSerializer(source='grupo', read_only=True)
    unidad_medida_display = serializers.CharField(source='get_unidad_medida_display', read_only=True)
    estado_stock = serializers.SerializerMethodField()
    criticidad_display = serializers.CharField(source='get_criticidad_display', read_only=True)
    valor_stock = serializers.SerializerMethodField()
    es_alimento_personal = serializers.BooleanField(read_only=True)
    vehiculos = serializers.PrimaryKeyRelatedField(many=True, queryset=Vehiculo.objects.all(), required=False)
    vehiculos_detalle = serializers.SerializerMethodField()

    class Meta:
        model = Producto
        fields = (
            'id', 'codigo', 'descripcion', 'categoria', 'categoria_detalle', 'ubicacion', 'ubicacion_detalle',
            'grupo', 'grupo_detalle', 'vehiculos', 'vehiculos_detalle',
            'unidad_medida', 'unidad_medida_display', 'stock_actual', 'stock_minimo', 'estado_stock',
            'costo_unitario', 'criticidad', 'criticidad_display', 'valor_stock',
            'clase_abc', 'score_abc', 'clasificado_en', 'es_alimento_personal',
            'notas', 'activo', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'stock_actual', 'grupo', 'created_at', 'updated_at', 'clase_abc', 'score_abc', 'clasificado_en',
        )
        # El validador de unicidad por defecto solo dice "ya existe"; lo reemplazamos por
        # validate_codigo para indicar dónde está el material o si está dado de baja.
        extra_kwargs = {'codigo': {'validators': []}}

    def validate_codigo(self, value):
        existente = Producto.objects.select_related('ubicacion').filter(codigo=value)
        if self.instance is not None:
            existente = existente.exclude(pk=self.instance.pk)
        existente = existente.first()
        if existente:
            raise serializers.ValidationError(mensaje_codigo_duplicado(existente))
        return value

    def get_vehiculos_detalle(self, obj):
        return [{'id': v.id, 'nombre': v.nombre} for v in obj.vehiculos.all()]

    def _validar_vehiculos(self, attrs, ubicacion):
        if attrs.get('vehiculos') and ubicacion is not None and ubicacion.nombre != Ubicacion.Nombre.TALLER:
            raise serializers.ValidationError({'vehiculos': 'Solo los productos del Taller se ligan a vehículos.'})

    def validate(self, attrs):
        if self.instance is not None:
            ubicacion = attrs.get('ubicacion')
            if ubicacion is not None and ubicacion.pk != self.instance.ubicacion_id:
                raise serializers.ValidationError(
                    {'ubicacion': 'Un producto no puede cambiar de ubicación; da de alta uno nuevo en la otra.'}
                )
            self._validar_vehiculos(attrs, self.instance.ubicacion)
            return attrs
        ubicacion, codigo = attrs.get('ubicacion'), attrs.get('codigo')
        self._validar_vehiculos(attrs, ubicacion)
        if ubicacion is not None and codigo and not ubicacion.codigo_valido(codigo):
            raise serializers.ValidationError(
                {'codigo': f'El código de {ubicacion} debe tener el formato {ubicacion.prefijo}-001.'}
            )
        return attrs

    def get_valor_stock(self, obj):
        return obj.stock_actual * obj.costo_unitario

    def get_estado_stock(self, obj):
        if obj.stock_actual <= 0:
            return 'critico'
        if obj.stock_minimo and obj.stock_minimo > 0 and obj.stock_actual <= obj.stock_minimo:
            return 'bajo'
        return 'normal'


class GrupoMaterialSerializer(serializers.ModelSerializer):
    ubicacion_detalle = UbicacionSerializer(source='ubicacion', read_only=True)
    creado_por_detalle = UsuarioResumenSerializer(source='creado_por', read_only=True)
    productos = ProductoSerializer(many=True, read_only=True)
    producto_ids = serializers.PrimaryKeyRelatedField(
        source='productos', queryset=Producto.objects.all(), many=True, write_only=True,
    )
    total_productos = serializers.SerializerMethodField()

    class Meta:
        model = GrupoMaterial
        fields = (
            'id', 'nombre', 'ubicacion', 'ubicacion_detalle', 'productos', 'producto_ids', 'total_productos',
            'creado_por', 'creado_por_detalle', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'ubicacion', 'creado_por', 'created_at', 'updated_at')

    def get_total_productos(self, obj):
        return sum(1 for p in obj.productos.all() if p.activo)

    def validate_producto_ids(self, value):
        if not value:
            raise serializers.ValidationError('Selecciona al menos un material para el grupo.')
        ubicaciones = {producto.ubicacion_id for producto in value}
        if len(ubicaciones) > 1:
            raise serializers.ValidationError('No se puede agrupar materiales de ubicaciones distintas.')
        if self.instance is not None and ubicaciones != {self.instance.ubicacion_id}:
            raise serializers.ValidationError('Los materiales deben ser de la misma ubicación del grupo.')
        return value

    def create(self, validated_data):
        productos = validated_data.pop('productos')
        grupo = GrupoMaterial.objects.create(
            ubicacion_id=productos[0].ubicacion_id,
            creado_por=self.context['request'].user,
            **validated_data,
        )
        Producto.objects.filter(pk__in=[p.pk for p in productos]).update(grupo=grupo)
        return grupo

    def update(self, instance, validated_data):
        productos = validated_data.pop('productos', None)
        instance = super().update(instance, validated_data)
        if productos is not None:
            ids_nuevos = [p.pk for p in productos]
            instance.productos.exclude(pk__in=ids_nuevos).update(grupo=None)
            Producto.objects.filter(pk__in=ids_nuevos).update(grupo=instance)
        return instance


class MovimientoInventarioSerializer(serializers.ModelSerializer):
    producto_detalle = ProductoSerializer(source='producto', read_only=True)
    responsable = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False)
    responsable_detalle = UsuarioResumenSerializer(source='responsable', read_only=True)
    validado_por_detalle = UsuarioResumenSerializer(source='validado_por', read_only=True)
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)
    vehiculo = serializers.PrimaryKeyRelatedField(
        queryset=Vehiculo.objects.all(),
        required=False,
        allow_null=True,
    )
    generador = serializers.PrimaryKeyRelatedField(
        queryset=Generador.objects.all(),
        required=False,
        allow_null=True,
    )
    generador_detalle = GeneradorResumenSerializer(source='generador', read_only=True)
    compra = serializers.SerializerMethodField()
    solicitud_folio = serializers.SerializerMethodField()
    retirado_por = serializers.PrimaryKeyRelatedField(
        queryset=PersonaReserva.objects.filter(activo=True), required=False, allow_null=True,
    )
    retirado_por_detalle = PersonaReservaSerializer(source='retirado_por', read_only=True)
    tiempo_comida_display = serializers.CharField(source='get_tiempo_comida_display', read_only=True)
    resguardo_cerrado_por_detalle = UsuarioResumenSerializer(source='resguardo_cerrado_por', read_only=True)

    class Meta:
        model = MovimientoInventario
        fields = (
            'id', 'producto', 'producto_detalle', 'tipo', 'tipo_display', 'cantidad',
            'stock_anterior', 'stock_resultante', 'responsable', 'responsable_detalle',
            'uso_descripcion', 'vehiculo_codigo', 'vehiculo', 'generador', 'generador_detalle',
            'proyecto_referencia', 'solicitud', 'solicitud_folio', 'fecha_movimiento',
            'fecha_hora_registro', 'validado', 'validado_por', 'validado_por_detalle',
            'rechazado', 'notas', 'foto_evidencia', 'compra',
            'en_resguardo', 'resguardo_lugar', 'resguardo_cerrado', 'resguardo_resolucion',
            'resguardo_cerrado_en', 'resguardo_cerrado_por_detalle',
            'tiempo_comida', 'tiempo_comida_display', 'retirado_por', 'retirado_por_detalle',
        )
        read_only_fields = (
            'id', 'stock_anterior', 'stock_resultante', 'solicitud', 'validado', 'validado_por',
            'rechazado', 'fecha_hora_registro',
            'resguardo_cerrado', 'resguardo_resolucion', 'resguardo_cerrado_en',
        )

    def get_solicitud_folio(self, obj):
        return obj.solicitud.folio if obj.solicitud_id else None

    def get_compra(self, obj):
        compra = getattr(obj, 'compra', None)
        return CompraSerializer(compra).data if compra else None

    def validate_fecha_movimiento(self, value):
        """Cambiar la fecha (ej. capturar el lunes una salida del fin de semana) es exclusivo
        de Administración; los demás roles siempre registran con la fecha de hoy."""
        if self.instance is not None and value == self.instance.fecha_movimiento:
            return value
        hoy = timezone.localdate()
        if self.instance is None and value == hoy:
            return value
        if self.context['request'].user.rol not in ROLES_CAMBIAN_FECHA:
            raise serializers.ValidationError('Solo Administración puede cambiar la fecha del movimiento.')
        if value > hoy:
            raise serializers.ValidationError('La fecha no puede ser futura.')
        return value

    def validate(self, data):
        producto = data.get('producto') or getattr(self.instance, 'producto', None)
        tipo = data.get('tipo', getattr(self.instance, 'tipo', None))
        cantidad = data.get('cantidad', getattr(self.instance, 'cantidad', None))

        if cantidad is not None and cantidad <= 0:
            raise serializers.ValidationError({'cantidad': 'La cantidad debe ser mayor a cero.'})

        # Las entradas de inventario ya no se registran por aquí: solo llegan a través de una
        # solicitud de material en Adquisiciones (Solicitud → Envío → Recepción → Dar entrada),
        # que ya no requiere un paso de validación aparte — ver DarEntradaRecepcionView.
        if self.instance is None and tipo == MovimientoInventario.Tipo.ENTRADA:
            raise serializers.ValidationError({
                'tipo': 'Las entradas de inventario solo se registran a través de una solicitud de material en Adquisiciones.'
            })

        # El chequeo de stock/vehículo solo aplica cuando se crea el movimiento o cuando
        # explícitamente se está cambiando la cantidad — así un PATCH que solo agrega
        # observaciones (notas) no vuelve a disparar estas validaciones contra el stock
        # actual, que puede haber bajado por movimientos posteriores.
        revisando_cantidad = self.instance is None or 'cantidad' in data
        if producto and tipo == MovimientoInventario.Tipo.SALIDA and cantidad is not None and revisando_cantidad:
            if cantidad > producto.stock_actual:
                raise serializers.ValidationError({
                    'cantidad': f'No hay suficiente stock. Stock actual: {producto.stock_actual} {producto.get_unidad_medida_display()}.'
                })

            # Salidas de combustibles (gasolina/diésel) requieren un destino: el vehiculo de
            # la flota que se carga, o el generador fijo que consume el combustible (ej.
            # Generador Azul). Se valida por nombre de categoría porque la FK a
            # CategoriaInventario puede cambiar entre instancias y solo nos interesa el caso
            # "Combustibles".
            categoria = getattr(producto, 'categoria', None)
            if categoria and categoria.nombre == CATEGORIA_COMBUSTIBLES:
                vehiculo = data.get('vehiculo')
                if vehiculo is None:
                    vehiculo = getattr(self.instance, 'vehiculo', None)
                generador = data.get('generador')
                if generador is None:
                    generador = getattr(self.instance, 'generador', None)
                if not vehiculo and not generador:
                    raise serializers.ValidationError({
                        'vehiculo': 'Debes seleccionar el vehículo o el generador al que se le carga el combustible.'
                    })

        if self.instance is None and producto and tipo == MovimientoInventario.Tipo.SALIDA:
            if producto.es_alimento_personal:
                errores = {}
                if not data.get('tiempo_comida'):
                    errores['tiempo_comida'] = 'Indica si fue para almuerzo, comida o cena.'
                if not data.get('retirado_por'):
                    errores['retirado_por'] = 'Indica quién del personal lo sacó.'
                if errores:
                    raise serializers.ValidationError(errores)
            else:
                data.pop('tiempo_comida', None)
                data.pop('retirado_por', None)

        en_resguardo = data.get('en_resguardo', getattr(self.instance, 'en_resguardo', False))
        if en_resguardo:
            resguardo_lugar = data.get('resguardo_lugar', getattr(self.instance, 'resguardo_lugar', ''))
            if not resguardo_lugar.strip():
                raise serializers.ValidationError({
                    'resguardo_lugar': 'Indica dónde quedó guardado el material.'
                })

        return data

    def create(self, validated_data):
        producto = validated_data['producto']
        cantidad = validated_data['cantidad']

        stock_anterior = producto.stock_actual
        stock_resultante = stock_anterior - cantidad

        if 'responsable' not in validated_data:
            validated_data['responsable'] = self.context['request'].user

        # Copia legible del vehículo o generador a la columna legacy vehiculo_codigo para que
        # los reportes y vistas históricas sigan mostrando algo entendible. Si el cliente ya
        # mandó vehiculo_codigo, respetamos lo que dijo.
        vehiculo = validated_data.get('vehiculo')
        generador = validated_data.get('generador')
        if not validated_data.get('vehiculo_codigo'):
            if vehiculo:
                validated_data['vehiculo_codigo'] = vehiculo.equipo or vehiculo.nombre
            elif generador:
                validated_data['vehiculo_codigo'] = generador.get_nombre_display()

        # Reportes e historial muestran uso_descripcion como motivo.
        if validated_data.get('tiempo_comida') and not validated_data.get('uso_descripcion'):
            validated_data['uso_descripcion'] = MovimientoInventario.TiempoComida(
                validated_data['tiempo_comida'],
            ).label

        producto.stock_actual = stock_resultante
        producto.save(update_fields=['stock_actual', 'updated_at'])

        # El producto se actualiza antes de crear el movimiento porque la señal
        # post_save (alerta de stock mínimo) lee producto.stock_actual desde la BD.
        return MovimientoInventario.objects.create(
            stock_anterior=stock_anterior, stock_resultante=stock_resultante, **validated_data,
        )


class CancelarMovimientoSerializer(serializers.Serializer):
    """Yajaira (o Superadmin) cancela una salida capturada mal — nunca Campo. Revierte el
    stock al valor previo al movimiento; no hay paso de 'aprobar' porque el stock ya se
    aplicó de inmediato al registrar la salida."""

    nota = serializers.CharField()

    def validate_nota(self, value):
        if not value.strip():
            raise serializers.ValidationError('Indica el motivo de la cancelación.')
        return value

    def validate(self, data):
        movimiento = self.instance
        if movimiento.tipo != MovimientoInventario.Tipo.SALIDA:
            raise serializers.ValidationError('Solo se pueden cancelar salidas.')
        if movimiento.rechazado:
            raise serializers.ValidationError('Esta salida ya fue cancelada.')
        return data

    def save(self):
        movimiento = self.instance
        request = self.context['request']
        nota = self.validated_data['nota']

        movimiento.rechazado = True
        movimiento.validado_por = request.user
        movimiento.notas = f'{movimiento.notas}\n\nCancelado: {nota}'.strip()

        producto = movimiento.producto
        producto.stock_actual = movimiento.stock_anterior
        producto.save(update_fields=['stock_actual', 'updated_at'])

        movimiento.save()
        return movimiento


class CerrarResguardoSerializer(serializers.Serializer):
    """Cierra una salida marcada como 'guardado para después': la cierra la misma persona de
    Campo que la registró, o Inventario/Administrador/Superadmin por ella. Si el material
    regresó sin usarse, restaura el stock (igual que CancelarMovimientoSerializer); si se usó,
    el stock ya estaba correcto desde que se registró la salida."""

    resolucion = serializers.ChoiceField(choices=MovimientoInventario.ResguardoResolucion.choices)
    nota = serializers.CharField(required=False, allow_blank=True)

    def validate(self, data):
        movimiento = self.instance
        if not movimiento.en_resguardo:
            raise serializers.ValidationError('Este movimiento no está marcado como resguardo.')
        if movimiento.resguardo_cerrado:
            raise serializers.ValidationError('Este resguardo ya fue cerrado.')
        return data

    def save(self):
        movimiento = self.instance
        request = self.context['request']
        resolucion = self.validated_data['resolucion']
        nota = self.validated_data.get('nota', '')

        movimiento.resguardo_cerrado = True
        movimiento.resguardo_resolucion = resolucion
        movimiento.resguardo_cerrado_en = timezone.now()
        movimiento.resguardo_cerrado_por = request.user
        if nota.strip():
            movimiento.notas = f'{movimiento.notas}\n\nResguardo cerrado: {nota}'.strip()

        if resolucion == MovimientoInventario.ResguardoResolucion.REGRESADO:
            producto = movimiento.producto
            producto.stock_actual = producto.stock_actual + movimiento.cantidad
            producto.save(update_fields=['stock_actual', 'updated_at'])

        movimiento.save()
        return movimiento


class ItemSolicitudSerializer(serializers.ModelSerializer):
    producto_detalle = ProductoSerializer(source='producto', read_only=True)

    class Meta:
        model = ItemSolicitud
        fields = (
            'id', 'producto', 'producto_detalle', 'descripcion_libre', 'cantidad_solicitada',
            'cantidad_enviada', 'cantidad_recibida', 'unidad', 'notas', 'es_producto_nuevo',
        )
        read_only_fields = ('id', 'cantidad_enviada', 'cantidad_recibida')

    def validate(self, data):
        producto = data.get('producto')
        descripcion_libre = data.get('descripcion_libre', '')
        if not producto and not descripcion_libre:
            raise serializers.ValidationError(
                'Cada ítem necesita un producto del catálogo o una descripción de producto nuevo.'
            )
        return data


class CompraSerializer(serializers.ModelSerializer):
    comprado_por = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    comprado_por_detalle = UsuarioResumenSerializer(source='comprado_por', read_only=True)
    registrado_por_detalle = UsuarioResumenSerializer(source='registrado_por', read_only=True)
    proveedor_ref_detalle = ProveedorSerializer(source='proveedor_ref', read_only=True)
    solicitud_folio = serializers.SerializerMethodField()
    producto_descripcion = serializers.SerializerMethodField()

    class Meta:
        model = Compra
        fields = (
            'id', 'solicitud', 'solicitud_folio', 'movimiento', 'producto_descripcion',
            'proveedor_ref', 'proveedor_ref_detalle', 'proveedor',
            'comprado_por', 'comprado_por_detalle', 'registrado_por', 'registrado_por_detalle',
            'monto_total', 'foto_factura', 'notas', 'fecha_compra', 'created_at',
        )
        read_only_fields = ('id', 'solicitud', 'movimiento', 'registrado_por', 'created_at')

    def get_solicitud_folio(self, obj):
        return obj.solicitud.folio if obj.solicitud_id else None

    def get_producto_descripcion(self, obj):
        return obj.movimiento.producto.descripcion if obj.movimiento_id else None


class SolicitudMaterialSerializer(serializers.ModelSerializer):
    items = ItemSolicitudSerializer(many=True)
    solicitante_detalle = UsuarioResumenSerializer(source='solicitante', read_only=True)
    created_by_detalle = UsuarioResumenSerializer(source='created_by', read_only=True)
    autorizado_por_detalle = UsuarioResumenSerializer(source='autorizado_por', read_only=True)
    area_display = serializers.CharField(source='get_area_display', read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)
    compra = serializers.SerializerMethodField()

    class Meta:
        model = SolicitudMaterial
        fields = (
            'id', 'folio', 'solicitante', 'solicitante_detalle', 'area', 'area_display',
            'descripcion_necesidad', 'estado', 'estado_display', 'autorizado_por', 'autorizado_por_detalle',
            'autorizado_en', 'notas_autorizacion', 'created_by', 'created_by_detalle',
            'created_at', 'updated_at', 'items', 'compra',
        )
        read_only_fields = (
            'id', 'folio', 'solicitante', 'autorizado_por', 'autorizado_en', 'notas_autorizacion',
            'created_by', 'created_at', 'updated_at',
        )

    def get_compra(self, obj):
        compra = getattr(obj, 'compra', None)
        return CompraSerializer(compra).data if compra else None

    def validate_estado(self, value):
        if self.instance is None and value not in (
            SolicitudMaterial.Estado.BORRADOR, SolicitudMaterial.Estado.ENVIADA,
        ):
            raise serializers.ValidationError('Al crear una solicitud solo puede quedar en borrador o enviada.')
        return value

    def validate_items(self, value):
        if self.instance is None and not value:
            raise serializers.ValidationError('Agrega al menos un material a la solicitud.')
        return value

    def create(self, validated_data):
        items_data = validated_data.pop('items')
        request = self.context['request']
        if validated_data.get('estado') == SolicitudMaterial.Estado.ENVIADA:
            # Las solicitudes de material ya no requieren autorización manual: la coordinación
            # (qué material, para qué proyecto) es comunicación directa entre solicitante y
            # quien captura, así que queda lista para compra de inmediato. La autorización
            # manual (autorizar/rechazar) queda reservada para cotizaciones de proyectos.
            validated_data['estado'] = SolicitudMaterial.Estado.AUTORIZADA
        solicitud = SolicitudMaterial.objects.create(
            solicitante=request.user, created_by=request.user, **validated_data,
        )
        for item_data in items_data:
            ItemSolicitud.objects.create(solicitud=solicitud, **item_data)
        return solicitud

    def update(self, instance, validated_data):
        validated_data.pop('items', None)
        return super().update(instance, validated_data)


class AutorizarSolicitudSerializer(serializers.Serializer):
    notas_autorizacion = serializers.CharField(required=False, allow_blank=True)

    def save(self):
        solicitud = self.instance
        request = self.context['request']
        solicitud.estado = SolicitudMaterial.Estado.AUTORIZADA
        solicitud.autorizado_por = request.user
        solicitud.autorizado_en = timezone.now()
        solicitud.notas_autorizacion = self.validated_data.get('notas_autorizacion', '')
        solicitud.save()
        return solicitud


class RechazarSolicitudSerializer(serializers.Serializer):
    notas_autorizacion = serializers.CharField()

    def validate_notas_autorizacion(self, value):
        if not value.strip():
            raise serializers.ValidationError('Debes indicar el motivo del rechazo.')
        return value

    def save(self):
        solicitud = self.instance
        request = self.context['request']
        solicitud.estado = SolicitudMaterial.Estado.RECHAZADA
        solicitud.autorizado_por = request.user
        solicitud.autorizado_en = timezone.now()
        solicitud.notas_autorizacion = self.validated_data['notas_autorizacion']
        solicitud.save()
        return solicitud


class FotoEnvioSerializer(serializers.ModelSerializer):
    class Meta:
        model = FotoEnvio
        fields = ('id', 'foto', 'descripcion', 'momento', 'uploaded_by', 'created_at')
        read_only_fields = ('id', 'uploaded_by', 'created_at')


class EnvioMaterialSerializer(serializers.ModelSerializer):
    enviado_por_detalle = UsuarioResumenSerializer(source='enviado_por', read_only=True)
    fotos = FotoEnvioSerializer(many=True, read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)

    class Meta:
        model = EnvioMaterial
        fields = (
            'id', 'solicitud', 'enviado_por', 'enviado_por_detalle', 'fecha_envio', 'hora_envio',
            'vehiculo', 'notas_envio', 'estado', 'estado_display', 'created_at', 'fotos',
        )
        read_only_fields = ('id', 'solicitud', 'enviado_por', 'estado', 'created_at')


class ItemRecepcionSerializer(serializers.ModelSerializer):
    item_solicitud_detalle = ItemSolicitudSerializer(source='item_solicitud', read_only=True)
    estado_item_display = serializers.CharField(source='get_estado_item_display', read_only=True)

    class Meta:
        model = ItemRecepcion
        fields = (
            'id', 'item_solicitud', 'item_solicitud_detalle', 'cantidad_recibida', 'estado_item',
            'estado_item_display', 'notas', 'foto',
        )
        read_only_fields = ('id',)


class RecepcionMaterialSerializer(serializers.ModelSerializer):
    recibido_por_detalle = UsuarioResumenSerializer(source='recibido_por', read_only=True)
    items = ItemRecepcionSerializer(many=True, read_only=True)
    estado_general_display = serializers.CharField(source='get_estado_general_display', read_only=True)
    entrada_confirmada_por_detalle = UsuarioResumenSerializer(source='entrada_confirmada_por', read_only=True)

    class Meta:
        model = RecepcionMaterial
        fields = (
            'id', 'envio', 'recibido_por', 'recibido_por_detalle', 'fecha_recepcion', 'hora_recepcion',
            'estado_general', 'estado_general_display', 'en_yarda', 'notas', 'audio',
            'entrada_confirmada', 'entrada_confirmada_por', 'entrada_confirmada_por_detalle',
            'entrada_confirmada_en', 'created_at', 'items',
        )
        read_only_fields = (
            'id', 'envio', 'recibido_por', 'entrada_confirmada', 'entrada_confirmada_por',
            'entrada_confirmada_en', 'created_at',
        )


class ReporteFaltanteDanioSerializer(serializers.ModelSerializer):
    reportado_por_detalle = UsuarioResumenSerializer(source='reportado_por', read_only=True)
    resuelto_por_detalle = UsuarioResumenSerializer(source='resuelto_por', read_only=True)
    producto_detalle = ProductoSerializer(source='producto', read_only=True)
    ubicacion_detalle = UbicacionSerializer(source='ubicacion', read_only=True)
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)

    class Meta:
        model = ReporteFaltanteDanio
        fields = (
            'id', 'producto', 'producto_detalle', 'descripcion', 'tipo', 'tipo_display',
            'reportado_por', 'reportado_por_detalle', 'ubicacion', 'ubicacion_detalle', 'foto',
            'estado', 'estado_display', 'resuelto_por', 'resuelto_por_detalle', 'resuelto_en',
            'notas_resolucion', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'reportado_por', 'estado', 'resuelto_por', 'resuelto_en', 'created_at', 'updated_at',
        )

    def create(self, validated_data):
        validated_data['reportado_por'] = self.context['request'].user
        return super().create(validated_data)


class ResolverReporteSerializer(serializers.Serializer):
    notas_resolucion = serializers.CharField(required=False, allow_blank=True)

    def save(self):
        reporte = self.instance
        request = self.context['request']
        reporte.estado = ReporteFaltanteDanio.Estado.RESUELTO
        reporte.resuelto_por = request.user
        reporte.resuelto_en = timezone.now()
        reporte.notas_resolucion = self.validated_data.get('notas_resolucion', '')
        reporte.save()
        return reporte


class RelacionComprasSerializer(serializers.ModelSerializer):
    generado_por_detalle = UsuarioResumenSerializer(source='generado_por', read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)
    compras = CompraSerializer(many=True, read_only=True)
    monto_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = RelacionCompras
        fields = (
            'id', 'folio', 'fecha_inicio', 'fecha_fin', 'compras', 'monto_total', 'generado_por',
            'generado_por_detalle', 'estado', 'estado_display', 'enviada_en', 'notas', 'created_at',
        )
        read_only_fields = (
            'id', 'folio', 'compras', 'monto_total', 'generado_por', 'estado', 'enviada_en', 'created_at',
        )
