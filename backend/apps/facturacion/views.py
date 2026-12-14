from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.flota.models import MovimientoVehiculo
from apps.inventario.models import Compra
from apps.proyectos.models import CompraProyecto

from .duplicados import (
    PosibleDuplicado,
    buscar_candidatas,
    calcular_hash,
    descartar,
    pares_sin_resolver,
    referencias_ocupadas,
    resumen,
    unificar,
    vincular,
)
from .excel import generar_excel_relacion
from .models import Factura, RelacionMensual
from .permissions import EsSuperadmin, PuedeVerFacturacion, PuedeVerResumen
from .serializers import (
    FacturaSerializer,
    GenerarRelacionSerializer,
    ImportarFacturasSerializer,
    RelacionMensualSerializer,
    ResolverDuplicadoSerializer,
    VincularSerializer,
)
from .services import archivo_nombre, crear_factura_desde_compra, crear_factura_desde_mantenimiento

MODULOS_IMPORTABLES = ('inventario', 'proyectos', 'flota')


class FacturaListCreateView(generics.ListCreateAPIView):
    serializer_class = FacturaSerializer
    permission_classes = [IsAuthenticated, PuedeVerFacturacion]

    def get_queryset(self):
        qs = Factura.objects.select_related('registrado_por')
        p = self.request.query_params
        mes = p.get('mes')
        modulo_origen = p.get('modulo_origen')
        q = p.get('q')
        if mes:
            qs = qs.filter(mes_reporte=mes)
        if modulo_origen:
            qs = qs.filter(modulo_origen=modulo_origen)
        if q:
            qs = qs.filter(Q(concepto__icontains=q) | Q(numero_factura__icontains=q))
        return qs


class FacturaDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Factura.objects.select_related('registrado_por')
    serializer_class = FacturaSerializer
    permission_classes = [IsAuthenticated, PuedeVerFacturacion]


class FacturasPorMesView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerFacturacion]

    def get(self, request):
        mes = request.query_params.get('mes')
        if not mes:
            return Response({'detail': 'Debes indicar el mes (formato YYYY-MM).'}, status=status.HTTP_400_BAD_REQUEST)
        facturas = Factura.objects.select_related('registrado_por').filter(mes_reporte=mes).order_by('fecha')
        return Response(FacturaSerializer(facturas, many=True, context={'request': request}).data)


class ResumenFacturacionView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerResumen]

    def get(self, request):
        hoy = timezone.localdate()
        mes_actual = f'{hoy.year}-{hoy.month:02d}'
        qs = Factura.objects.filter(mes_reporte=mes_actual)

        desglose = list(
            qs.values('modulo_origen').annotate(total=Sum('importe'), numero_facturas=Count('id')).order_by('-total')
        )

        return Response({
            'mes': mes_actual,
            'total': qs.aggregate(total=Sum('importe'))['total'] or 0,
            'numero_facturas': qs.count(),
            'desglose_por_modulo': desglose,
        })


class GenerarRelacionView(APIView):
    permission_classes = [IsAuthenticated, EsSuperadmin]

    def post(self, request):
        serializer = GenerarRelacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        mes = serializer.validated_data['mes']

        facturas = Factura.objects.filter(mes_reporte=mes).order_by('fecha')
        if not facturas.exists():
            return Response(
                {'detail': f'No hay facturas registradas para {mes}.'}, status=status.HTTP_400_BAD_REQUEST,
            )

        pendientes = pares_sin_resolver(mes)
        if pendientes and str(request.data.get('confirmar', '')).lower() != 'true':
            return Response(
                {'detail': f'Hay {len(pendientes)} posible(s) duplicado(s) sin revisar en {mes}. '
                           'Revísalos en Facturación → Duplicados.', 'duplicados': len(pendientes)},
                status=status.HTTP_409_CONFLICT,
            )

        wb, total = generar_excel_relacion(facturas)
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        relacion, _ = RelacionMensual.objects.update_or_create(
            mes=mes,
            defaults={'generado_por': request.user, 'total': total, 'numero_facturas': facturas.count()},
        )
        relacion.archivo_excel.save(f'Relacion_{mes}_RSM.xlsx', ContentFile(buffer.read()), save=True)

        return Response(
            RelacionMensualSerializer(relacion, context={'request': request}).data, status=status.HTTP_201_CREATED,
        )


class RelacionMensualListView(generics.ListAPIView):
    queryset = RelacionMensual.objects.select_related('generado_por')
    serializer_class = RelacionMensualSerializer
    permission_classes = [IsAuthenticated, PuedeVerFacturacion]


def _fuentes(modulo, ids=None):
    """Compras/mantenimientos con comprobante, en una forma común: (objeto, datos, archivo)."""
    if modulo == 'inventario':
        qs = Compra.objects.select_related('comprado_por').order_by('-fecha_compra')
    elif modulo == 'flota':
        qs = (MovimientoVehiculo.objects.filter(costo__gt=0).exclude(factura='')
              .select_related('vehiculo', 'proveedor').order_by('-fecha', '-created_at'))
    else:
        qs = (CompraProyecto.objects.select_related('proyecto', 'contratista_proveedor')
              .prefetch_related('fotos').order_by('-fecha_compra', '-created_at'))
    if ids is not None:
        qs = qs.filter(id__in=ids)

    for o in qs:
        if modulo == 'inventario':
            archivo = o.foto_factura
            datos = {'fecha': o.fecha_compra, 'concepto': o.proveedor or f'Compra de inventario #{o.id}',
                     'importe': o.monto_total, 'referencia_descripcion': f'Compra de inventario #{o.id}'}
        elif modulo == 'flota':
            if not o.factura:
                continue
            archivo = o.factura
            datos = {'fecha': o.fecha, 'concepto': o.proveedor.nombre if o.proveedor_id else o.concepto,
                     'importe': o.costo, 'referencia_descripcion': f'Mantenimiento {o.vehiculo.nombre} — {o.concepto}'}
        else:
            foto = o.fotos.first()
            if not foto:
                continue
            archivo = foto.foto
            proveedor = o.contratista_proveedor.nombre if o.contratista_proveedor_id else o.proveedor_nombre
            datos = {'fecha': o.fecha_compra or timezone.localdate(), 'concepto': proveedor or o.descripcion[:300],
                     'importe': o.monto_total, 'referencia_descripcion': f'{o.folio_compra} — proyecto {o.proyecto.folio}'}
        yield o, datos, archivo


def _parecidas(datos, archivo):
    return buscar_candidatas(
        archivo_hash=calcular_hash(archivo), concepto=datos['concepto'], importe=datos['importe'], fecha=datos['fecha'],
    )


def _crear_desde_proyecto(compra, datos, archivo, usuario):
    factura = Factura(
        numero_factura=compra.folio_compra,
        fecha=datos['fecha'],
        concepto=datos['concepto'],
        importe=datos['importe'],
        modulo_origen=Factura.ModuloOrigen.PROYECTOS,
        referencia_id=compra.id,
        referencia_descripcion=datos['referencia_descripcion'],
        notas=compra.notas,
        registrado_por=usuario,
    )
    if archivo:
        factura.archivo.save(archivo_nombre(archivo), ContentFile(archivo.read()), save=False)
    factura.save()
    return factura


class ImportarFacturasView(APIView):
    """Minerva jala las compras/mantenimientos con comprobante de otros módulos. Antes de importar se
    comparan contra lo ya registrado: si es la misma se vincula en vez de duplicarla."""

    permission_classes = [IsAuthenticated, EsSuperadmin]

    def get(self, request):
        modulo = request.query_params.get('modulo')
        if modulo not in MODULOS_IMPORTABLES:
            return Response(
                {'detail': 'Módulo inválido. Usa "inventario", "proyectos" o "flota".'}, status=status.HTTP_400_BAD_REQUEST,
            )
        ocupadas = referencias_ocupadas(modulo)
        data = []
        for o, datos, archivo in _fuentes(modulo):
            ya_importada = o.id in ocupadas
            data.append({
                'id': o.id, **datos, 'ya_importada': ya_importada,
                'archivo_url': request.build_absolute_uri(archivo.url) if archivo else None,
                'posibles_duplicados': [] if ya_importada else [resumen(*c) for c in _parecidas(datos, archivo)],
            })
        return Response(data)

    @transaction.atomic
    def post(self, request):
        serializer = ImportarFacturasSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        modulo = serializer.validated_data['modulo']
        motivos = serializer.validated_data['motivos']
        ocupadas = referencias_ocupadas(modulo)
        ids_nuevas = [i for i in serializer.validated_data['ids'] if i not in ocupadas]

        creadas = []
        for o, datos, archivo in _fuentes(modulo, ids_nuevas):
            parecidas = _parecidas(datos, archivo)
            motivo = motivos.get(str(o.id), '').strip()
            if parecidas and (not motivo or any(nivel == 'bloqueo' for _, nivel, _ in parecidas)):
                raise PosibleDuplicado(parecidas, detail=f'"{datos["concepto"]}" parece estar ya registrada.')
            if modulo == 'inventario':
                factura, _ = crear_factura_desde_compra(o, request.user)
            elif modulo == 'flota':
                factura, _ = crear_factura_desde_mantenimiento(o, request.user)
            else:
                factura = _crear_desde_proyecto(o, datos, archivo, request.user)
            for otra, _, _ in parecidas:
                descartar(factura, otra, motivo, request.user)
            creadas.append(factura)

        return Response(
            FacturaSerializer(creadas, many=True, context={'request': request}).data, status=status.HTTP_201_CREATED,
        )


class VincularFacturaView(APIView):
    """"Es la misma": liga la compra de otro módulo a la factura que ya existe."""

    permission_classes = [IsAuthenticated, EsSuperadmin]

    def post(self, request):
        serializer = VincularSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        if d['referencia_id'] in referencias_ocupadas(d['modulo']):
            return Response({'detail': 'Ese registro ya está ligado a una factura.'}, status=status.HTTP_400_BAD_REQUEST)
        fuente = next(_fuentes(d['modulo'], [d['referencia_id']]), None)
        if not fuente:
            return Response({'detail': 'No se encontró el registro a vincular.'}, status=status.HTTP_404_NOT_FOUND)
        vincular(d['factura'], d['modulo'], d['referencia_id'], fuente[1]['referencia_descripcion'], request.user)
        return Response({'detail': 'Vinculada.'}, status=status.HTTP_201_CREATED)


class DuplicadosView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerFacturacion]

    def get(self, request):
        return Response(pares_sin_resolver(request.query_params.get('mes')))

    def post(self, request):
        serializer = ResolverDuplicadoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        if d['accion'] == 'unificar':
            unificar(d['conservar'], d['otra'], request.user)
        else:
            descartar(d['conservar'], d['otra'], d['motivo'], request.user)
        return Response({'detail': 'Listo.'})
