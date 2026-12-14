from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from .models import (
    AbonoPrestamo, Capacitacion, DocumentoEmpleado, Empleado, EquipoEntregado, Familiar, Incidencia, Prestamo, Raya,
    RayaLinea, SolicitudVacaciones,
)
from .services import ReglaNegocio, resumen_vacaciones, validar_solicitud


class FamiliarSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)

    class Meta:
        model = Familiar
        fields = '__all__'


class FamiliarAltaSerializer(serializers.ModelSerializer):
    """Familiar capturado en el mismo formato de alta: el empleado todavía no existe."""

    class Meta:
        model = Familiar
        fields = ('tipo', 'nombre', 'parentesco', 'edad', 'telefono', 'domicilio')


class DocumentoSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)
    archivo_url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoEmpleado
        fields = ('id', 'empleado', 'tipo', 'tipo_display', 'descripcion', 'archivo', 'archivo_url',
                  'fecha_documento', 'fecha_vencimiento', 'created_at')
        read_only_fields = ('id', 'created_at')
        extra_kwargs = {'archivo': {'write_only': True}}

    def get_archivo_url(self, obj):
        return f'/api/v1/personal/documentos/{obj.pk}/archivo/'


class IncidenciaSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)
    empleado_nombre = serializers.CharField(source='empleado.nombre', read_only=True)
    archivo_url = serializers.SerializerMethodField()

    class Meta:
        model = Incidencia
        fields = ('id', 'empleado', 'empleado_nombre', 'tipo', 'tipo_display', 'fecha_inicio', 'fecha_fin', 'dias',
                  'con_goce_sueldo', 'descripcion', 'archivo', 'archivo_url', 'created_at')
        read_only_fields = ('id', 'created_at')
        extra_kwargs = {'archivo': {'write_only': True, 'required': False}}

    def get_archivo_url(self, obj):
        return f'/api/v1/personal/incidencias/{obj.pk}/archivo/' if obj.archivo else None

    def validate(self, attrs):
        inicio = attrs.get('fecha_inicio', getattr(self.instance, 'fecha_inicio', None))
        fin = attrs.get('fecha_fin', getattr(self.instance, 'fecha_fin', None))
        if inicio and fin and fin < inicio:
            raise serializers.ValidationError({'fecha_fin': 'La fecha final no puede ser anterior a la inicial.'})
        return attrs


class CapacitacionSerializer(serializers.ModelSerializer):
    constancia_url = serializers.SerializerMethodField()

    class Meta:
        model = Capacitacion
        fields = ('id', 'empleado', 'nombre', 'institucion', 'fecha', 'horas', 'fecha_vencimiento', 'constancia',
                  'constancia_url', 'notas')
        extra_kwargs = {'constancia': {'write_only': True, 'required': False}}

    def get_constancia_url(self, obj):
        return f'/api/v1/personal/capacitaciones/{obj.pk}/archivo/' if obj.constancia else None


class EquipoSerializer(serializers.ModelSerializer):
    class Meta:
        model = EquipoEntregado
        fields = '__all__'


class AbonoSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)

    class Meta:
        model = AbonoPrestamo
        fields = ('id', 'prestamo', 'fecha', 'monto', 'tipo', 'tipo_display', 'notas', 'created_at')
        read_only_fields = ('id', 'created_at')

    def validate(self, attrs):
        prestamo = attrs.get('prestamo') or self.instance.prestamo
        if self.instance is None:
            if prestamo.estatus != Prestamo.Estatus.ACTIVO:
                raise serializers.ValidationError('Solo se pueden registrar abonos a préstamos activos.')
            if attrs['monto'] > prestamo.saldo:
                raise serializers.ValidationError({'monto': f'El abono excede el saldo pendiente (${prestamo.saldo}).'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        validated_data['registrado_por'] = self.context['request'].user
        abono = super().create(validated_data)
        abono.prestamo.actualizar_estatus()
        return abono


class PrestamoSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(source='empleado.nombre', read_only=True)
    estatus_display = serializers.CharField(source='get_estatus_display', read_only=True)
    total_abonado = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    saldo = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    abonos = AbonoSerializer(many=True, read_only=True)
    semanas_restantes = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = ('id', 'empleado', 'empleado_nombre', 'fecha', 'monto', 'descuento_semanal', 'motivo', 'estatus',
                  'estatus_display', 'notas', 'total_abonado', 'saldo', 'semanas_restantes', 'abonos', 'created_at')
        read_only_fields = ('id', 'created_at', 'abonos')

    def get_semanas_restantes(self, obj):
        if obj.estatus != Prestamo.Estatus.ACTIVO or obj.descuento_semanal <= 0:
            return 0
        restante = obj.saldo / obj.descuento_semanal
        return int(restante) + (1 if restante % 1 else 0)

    def validate(self, attrs):
        monto = attrs.get('monto', getattr(self.instance, 'monto', None))
        desc = attrs.get('descuento_semanal', getattr(self.instance, 'descuento_semanal', None))
        if monto and desc and desc > monto:
            raise serializers.ValidationError({'descuento_semanal': 'El descuento no puede ser mayor al monto.'})
        empleado = attrs.get('empleado')
        if self.instance is None and empleado and empleado.estatus != Empleado.Estatus.ACTIVO:
            raise serializers.ValidationError({'empleado': 'No se puede prestar a un empleado dado de baja.'})
        if self.instance is not None:
            if 'monto' in attrs and attrs['monto'] < self.instance.total_abonado:
                raise serializers.ValidationError({'monto': 'El monto no puede ser menor a lo ya abonado.'})
            if 'empleado' in attrs and attrs['empleado'] != self.instance.empleado:
                raise serializers.ValidationError({'empleado': 'No se puede cambiar el empleado de un préstamo.'})
        return attrs

    def create(self, validated_data):
        validated_data['registrado_por'] = self.context['request'].user
        return super().create(validated_data)

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        instance.actualizar_estatus()
        return instance


class EmpleadoListSerializer(serializers.ModelSerializer):
    edad = serializers.IntegerField(read_only=True)
    antiguedad_anios = serializers.IntegerField(read_only=True)
    estatus_display = serializers.CharField(source='get_estatus_display', read_only=True)
    saldo_prestamos = serializers.SerializerMethodField()

    class Meta:
        model = Empleado
        fields = ('id', 'nombre', 'puesto', 'area', 'estatus', 'estatus_display', 'telefono', 'fecha_ingreso',
                  'fecha_ingreso_imss', 'edad', 'antiguedad_anios', 'foto', 'saldo_prestamos')

    def get_saldo_prestamos(self, obj):
        return sum((p.saldo for p in obj.prestamos.all() if p.estatus == Prestamo.Estatus.ACTIVO), Decimal('0'))


class EmpleadoSerializer(serializers.ModelSerializer):
    edad = serializers.IntegerField(read_only=True)
    antiguedad_anios = serializers.IntegerField(read_only=True)
    estatus_display = serializers.CharField(source='get_estatus_display', read_only=True)
    vacaciones = serializers.SerializerMethodField()
    familiares = FamiliarAltaSerializer(many=True, write_only=True, required=False)

    class Meta:
        model = Empleado
        fields = '__all__'
        read_only_fields = ('id', 'created_at', 'updated_at')

    def get_vacaciones(self, obj):
        return resumen_vacaciones(obj)

    @transaction.atomic
    def create(self, validated_data):
        familiares = validated_data.pop('familiares', [])
        empleado = super().create(validated_data)
        Familiar.objects.bulk_create(Familiar(empleado=empleado, **f) for f in familiares)
        return empleado

    def update(self, instance, validated_data):
        # Después del alta, los familiares se editan en su propia sección.
        validated_data.pop('familiares', None)
        return super().update(instance, validated_data)

    def validate(self, attrs):
        for campo in ('curp', 'rfc'):
            if campo in attrs and attrs[campo]:
                attrs[campo] = attrs[campo].strip().upper()
        curp = attrs.get('curp')
        if curp:
            dup = Empleado.objects.filter(curp=curp)
            if self.instance:
                dup = dup.exclude(pk=self.instance.pk)
            if dup.exists():
                raise serializers.ValidationError({'curp': 'Ya existe un empleado con esta CURP.'})
        estatus = attrs.get('estatus', getattr(self.instance, 'estatus', None))
        baja = attrs.get('fecha_baja', getattr(self.instance, 'fecha_baja', None))
        if estatus == Empleado.Estatus.BAJA and not baja:
            raise serializers.ValidationError({'fecha_baja': 'Indica la fecha de baja.'})
        return attrs


class SolicitudVacacionesSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(source='empleado.nombre', read_only=True)
    estatus_display = serializers.CharField(source='get_estatus_display', read_only=True)

    class Meta:
        model = SolicitudVacaciones
        fields = ('id', 'empleado', 'empleado_nombre', 'fecha_inicio', 'fecha_fin', 'dias', 'estatus', 'estatus_display',
                  'notas', 'motivo_rechazo', 'resuelta_en', 'created_at')
        read_only_fields = ('id', 'estatus', 'motivo_rechazo', 'resuelta_en', 'created_at')

    def validate(self, attrs):
        try:
            validar_solicitud(attrs['empleado'], attrs['fecha_inicio'], attrs['fecha_fin'], attrs['dias'])
        except ReglaNegocio as e:
            raise serializers.ValidationError({'detail': str(e)})
        return attrs

    def create(self, validated_data):
        validated_data['solicitada_por'] = self.context['request'].user
        return super().create(validated_data)


class RayaLineaSerializer(serializers.ModelSerializer):
    empleado_nombre = serializers.CharField(source='empleado.nombre', read_only=True)
    neto = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    prestamos_activos = serializers.SerializerMethodField()

    class Meta:
        model = RayaLinea
        fields = ('id', 'raya', 'empleado', 'empleado_nombre', 'sueldo_base', 'extras', 'bonos', 'deducciones',
                  'prestamo', 'descuento_prestamo', 'neto', 'notas', 'prestamos_activos')
        read_only_fields = ('id',)

    def get_prestamos_activos(self, obj):
        return [{'id': p.id, 'saldo': p.saldo, 'descuento_semanal': p.descuento_semanal, 'motivo': p.motivo}
                for p in obj.empleado.prestamos.all() if p.estatus == Prestamo.Estatus.ACTIVO]

    def validate(self, attrs):
        raya = attrs.get('raya') or self.instance.raya
        if raya.estatus != Raya.Estatus.BORRADOR:
            raise serializers.ValidationError('La raya ya está pagada; reábrela para editarla.')
        if self.instance and (
            ('empleado' in attrs and attrs['empleado'] != self.instance.empleado)
            or ('raya' in attrs and attrs['raya'] != self.instance.raya)
        ):
            raise serializers.ValidationError('No se puede cambiar el empleado ni la raya de una línea.')
        prestamo = attrs.get('prestamo', getattr(self.instance, 'prestamo', None))
        empleado = attrs.get('empleado') or self.instance.empleado
        desc = attrs.get('descuento_prestamo', getattr(self.instance, 'descuento_prestamo', 0))
        if prestamo and prestamo.empleado_id != empleado.id:
            raise serializers.ValidationError({'prestamo': 'El préstamo no es de este empleado.'})
        if desc and desc > 0 and not prestamo:
            raise serializers.ValidationError({'prestamo': 'Elige el préstamo al que se aplica el descuento.'})
        if prestamo and desc and desc > prestamo.saldo:
            raise serializers.ValidationError({'descuento_prestamo': f'Excede el saldo del préstamo (${prestamo.saldo}).'})
        return attrs


class RayaSerializer(serializers.ModelSerializer):
    total = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    estatus_display = serializers.CharField(source='get_estatus_display', read_only=True)
    num_empleados = serializers.SerializerMethodField()
    lineas = RayaLineaSerializer(many=True, read_only=True)

    class Meta:
        model = Raya
        fields = ('id', 'fecha_inicio', 'fecha_fin', 'estatus', 'estatus_display', 'fecha_pago', 'notas', 'total',
                  'num_empleados', 'lineas', 'created_at')
        read_only_fields = ('id', 'estatus', 'fecha_pago', 'created_at')

    def get_num_empleados(self, obj):
        return len(obj.lineas.all())

    def validate(self, attrs):
        inicio = attrs.get('fecha_inicio', getattr(self.instance, 'fecha_inicio', None))
        fin = attrs.get('fecha_fin', getattr(self.instance, 'fecha_fin', None))
        if inicio and fin and fin < inicio:
            raise serializers.ValidationError({'fecha_fin': 'La fecha final no puede ser anterior a la inicial.'})
        if self.instance and self.instance.estatus != Raya.Estatus.BORRADOR:
            raise serializers.ValidationError('La raya ya está pagada; reábrela para editarla.')
        return attrs
