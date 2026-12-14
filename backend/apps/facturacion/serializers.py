from django.contrib.auth import get_user_model
from rest_framework import serializers

from .duplicados import PosibleDuplicado, buscar_candidatas, calcular_hash, descartar
from .models import Factura, RelacionMensual

User = get_user_model()


class UsuarioResumenSerializer(serializers.ModelSerializer):
    nombre = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'username', 'nombre', 'rol')

    def get_nombre(self, obj):
        return obj.get_full_name() or obj.username


class FacturaSerializer(serializers.ModelSerializer):
    modulo_origen_display = serializers.CharField(source='get_modulo_origen_display', read_only=True)
    registrado_por_detalle = UsuarioResumenSerializer(source='registrado_por', read_only=True)

    # Obligatorio para guardar una factura que se parece a otra ("es otra factura porque…").
    motivo_no_duplicado = serializers.CharField(write_only=True, required=False, max_length=300)

    class Meta:
        model = Factura
        fields = (
            'id', 'folio_interno', 'numero_factura', 'fecha', 'concepto', 'importe', 'archivo',
            'modulo_origen', 'modulo_origen_display', 'referencia_id', 'referencia_descripcion',
            'mes_reporte', 'mes_reporte_manual', 'notas', 'registrado_por', 'registrado_por_detalle', 'created_at', 'updated_at',
            'motivo_no_duplicado',
        )
        read_only_fields = ('id', 'folio_interno', 'mes_reporte_manual', 'registrado_por', 'created_at', 'updated_at')

    mes_reporte = serializers.RegexField(
        regex=r'^\d{4}-(0[1-9]|1[0-2])$', required=False, allow_blank=True,
        error_messages={'invalid': 'El mes del reporte debe tener formato AAAA-MM, ej. "2026-12".'},
    )

    def validate(self, attrs):
        # Si se manda un mes distinto al de la fecha, queda fijo (manual); si coincide o viene vacío, vuelve
        # a seguir a la fecha.
        if 'mes_reporte' in attrs:
            fecha = attrs.get('fecha') or getattr(self.instance, 'fecha', None)
            mes = attrs['mes_reporte']
            derivado = f'{fecha.year}-{fecha.month:02d}' if fecha else ''
            attrs['mes_reporte_manual'] = bool(mes) and mes != derivado
            if not mes:
                attrs['mes_reporte'] = derivado
        self._revisar_duplicados(attrs)
        return attrs

    def _revisar_duplicados(self, attrs):
        motivo = attrs.pop('motivo_no_duplicado', '')
        self._parecidas = []
        comparables = ('archivo', 'numero_factura', 'concepto', 'importe', 'fecha')
        if self.instance and not any(
            c in attrs and (c == 'archivo' or attrs[c] != getattr(self.instance, c)) for c in comparables
        ):
            return
        valor = lambda c: attrs.get(c, getattr(self.instance, c, None))  # noqa: E731
        archivo_hash = calcular_hash(attrs['archivo']) if attrs.get('archivo') else getattr(self.instance, 'archivo_hash', '')
        candidatas = buscar_candidatas(
            archivo_hash=archivo_hash, numero_factura=valor('numero_factura'), concepto=valor('concepto'),
            importe=valor('importe'), fecha=valor('fecha'), excluir=self.instance,
        )
        if candidatas and (not motivo or any(nivel == 'bloqueo' for _, nivel, _ in candidatas)):
            raise PosibleDuplicado(candidatas)
        self._parecidas = [(f, motivo) for f, _, _ in candidatas]

    def _registrar_descartes(self, factura):
        for otra, motivo in self._parecidas:
            descartar(factura, otra, motivo, self.context['request'].user)
        return factura

    def validate_importe(self, value):
        if value <= 0:
            raise serializers.ValidationError('El importe debe ser mayor a cero.')
        return value

    def create(self, validated_data):
        validated_data['registrado_por'] = self.context['request'].user
        return self._registrar_descartes(super().create(validated_data))

    def update(self, instance, validated_data):
        return self._registrar_descartes(super().update(instance, validated_data))


class RelacionMensualSerializer(serializers.ModelSerializer):
    generado_por_detalle = UsuarioResumenSerializer(source='generado_por', read_only=True)

    class Meta:
        model = RelacionMensual
        fields = (
            'id', 'mes', 'generado_por', 'generado_por_detalle', 'total', 'numero_facturas',
            'archivo_excel', 'notas', 'created_at',
        )
        read_only_fields = fields


class GenerarRelacionSerializer(serializers.Serializer):
    mes = serializers.RegexField(regex=r'^\d{4}-(0[1-9]|1[0-2])$', error_messages={
        'invalid': 'El mes debe tener formato YYYY-MM, ej. "2026-05".',
    })


class ImportarFacturasSerializer(serializers.Serializer):
    MODULO_CHOICES = ('inventario', 'proyectos', 'flota')

    modulo = serializers.ChoiceField(choices=MODULO_CHOICES)
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    # {id: motivo} para las que se parecen a una factura existente pero son otra.
    motivos = serializers.DictField(child=serializers.CharField(max_length=300), required=False, default=dict)


class VincularSerializer(serializers.Serializer):
    factura = serializers.PrimaryKeyRelatedField(queryset=Factura.objects.all())
    modulo = serializers.ChoiceField(choices=ImportarFacturasSerializer.MODULO_CHOICES)
    referencia_id = serializers.IntegerField()


class ResolverDuplicadoSerializer(serializers.Serializer):
    conservar = serializers.PrimaryKeyRelatedField(queryset=Factura.objects.all())
    otra = serializers.PrimaryKeyRelatedField(queryset=Factura.objects.all())
    accion = serializers.ChoiceField(choices=('unificar', 'descartar'))
    motivo = serializers.CharField(required=False, allow_blank=True, default='', max_length=300)

    def validate(self, attrs):
        if attrs['conservar'] == attrs['otra']:
            raise serializers.ValidationError('Elige dos facturas distintas.')
        if attrs['accion'] == 'descartar' and not attrs['motivo']:
            raise serializers.ValidationError({'motivo': 'Escribe por qué son facturas distintas.'})
        return attrs
