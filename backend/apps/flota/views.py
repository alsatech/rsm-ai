from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventario.models import Producto, Ubicacion
from apps.proyectos.models import Proyecto

from .models import AlertaFlota, AudioChecklist, CambioAceite, ChecklistVehiculo, FotoChecklist, FotoMantenimiento, MantenimientoTraila, MovimientoVehiculo, Vehiculo
from .permissions import (
    PuedeCrearChecklist,
    PuedeEliminarVehiculo,
    PuedeGestionarVehiculo,
    PuedeRegistrarCambioAceite,
    PuedeValidarChecklist,
    PuedeVerAlertas,
    PuedeVerIncidencias,
)
from .serializers import (
    AdvertenciaChecklistSerializer,
    AlertaFlotaSerializer,
    AudioChecklistSerializer,
    CambioAceiteSerializer,
    ChecklistVehiculoSerializer,
    FotoChecklistSerializer,
    MANTENIMIENTO_MAX_FOTOS,
    MantenimientoTrailaSerializer,
    MovimientoCostoSerializer,
    MovimientoVehiculoSerializer,
    PiezaTallerSerializer,
    ResolverAlertaSerializer,
    SalidaRelacionadaSerializer,
    ValidarChecklistSerializer,
    VehiculoSerializer,
)


class ProyectosDisponiblesView(APIView):
    """Opciones del selector de proyecto en el checklist de salida.

    Campo no tiene acceso al módulo de Proyectos, así que aquí solo se exponen
    folio y nombre (sin presupuestos ni detalle) de los proyectos vigentes.
    """

    permission_classes = [IsAuthenticated, PuedeCrearChecklist]

    def get(self, request):
        proyectos = (
            Proyecto.objects.exclude(estado__in=[Proyecto.Estado.COMPLETADO, Proyecto.Estado.CANCELADO])
            .order_by('nombre')
            .values('id', 'folio', 'nombre')
        )
        return Response(list(proyectos))


class VehiculoListCreateView(generics.ListCreateAPIView):
    serializer_class = VehiculoSerializer
    queryset = Vehiculo.objects.all()

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeGestionarVehiculo()]
        return [IsAuthenticated()]


class VehiculoDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Vehiculo.objects.all()
    serializer_class = VehiculoSerializer

    def get_permissions(self):
        if self.request.method == 'DELETE':
            return [IsAuthenticated(), PuedeEliminarVehiculo()]
        if self.request.method == 'PATCH':
            return [IsAuthenticated(), PuedeGestionarVehiculo()]
        return [IsAuthenticated()]


class VehiculoHistorialView(APIView):
    """GET /vehiculos/{id}/historial/ — checklists del vehículo, más recientes primero."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        vehiculo = get_object_or_404(Vehiculo, pk=pk)
        checklists = vehiculo.checklists.select_related('responsable', 'validado_por', 'traila').prefetch_related(
            'fotos', 'audios', 'advertencias__creada_por',
        )
        serializer = ChecklistVehiculoSerializer(checklists, many=True, context={'request': request})
        return Response(serializer.data)


class SalidasPendientesListView(generics.ListAPIView):
    """GET /checklists/salidas-pendientes/?vehiculo=<id>&fecha=<YYYY-MM-DD>&dias_atras=<0|1>

    Devuelve las **salidas** del vehículo indicado, **sin llegada vinculada**, en la
    ventana de tiempo permitida:

      - `dias_atras=0` (default): solo del día indicado.
      - `dias_atras=1`: del día indicado + el día anterior (holgura para cerrar
        salidas que quedaron abiertas de un día para otro, p.ej. turno nocturno).

    La regla dura "no se puede cerrar una salida de hace 2+ días" se valida también
    en el serializer al guardar la llegada.
    """
    serializer_class = SalidaRelacionadaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        vehiculo = self.request.query_params.get('vehiculo')
        fecha_str = self.request.query_params.get('fecha')
        try:
            dias_atras = max(0, min(1, int(self.request.query_params.get('dias_atras', 0))))
        except (TypeError, ValueError):
            dias_atras = 0

        if fecha_str:
            try:
                fecha = timezone.datetime.strptime(fecha_str, '%Y-%m-%d').date()
            except ValueError:
                fecha = timezone.now().date()
        else:
            fecha = timezone.now().date()

        fecha_desde = fecha - timezone.timedelta(days=dias_atras)

        qs = ChecklistVehiculo.objects.select_related(
            'vehiculo', 'responsable'
        ).filter(
            tipo_reporte=ChecklistVehiculo.TipoReporte.SALIDA,
            fecha_hora__date__gte=fecha_desde,
            fecha_hora__date__lte=fecha,
            llegadas=None,
        ).order_by('fecha_hora')

        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        return qs


class ChecklistListCreateView(generics.ListCreateAPIView):
    serializer_class = ChecklistVehiculoSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeCrearChecklist()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = ChecklistVehiculo.objects.select_related(
            'vehiculo', 'responsable', 'validado_por', 'traila'
        ).prefetch_related('fotos', 'audios', 'advertencias__creada_por')
        p = self.request.query_params

        vehiculo = p.get('vehiculo')
        tipo_reporte = p.get('tipo_reporte')
        responsable = p.get('responsable')
        fecha = p.get('fecha')
        validado = p.get('validado')

        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        if tipo_reporte:
            qs = qs.filter(tipo_reporte=tipo_reporte)
        if responsable:
            qs = qs.filter(responsable_id=responsable)
        if fecha:
            qs = qs.filter(fecha_hora__date=fecha)
        if validado is not None:
            qs = qs.filter(validado=validado.lower() == 'true')

        return qs

    def perform_create(self, serializer):
        extra = {}
        if 'responsable' not in serializer.validated_data:
            extra['responsable'] = self.request.user
        serializer.save(**extra)


class ChecklistDetailView(generics.RetrieveUpdateAPIView):
    queryset = ChecklistVehiculo.objects.select_related(
        'vehiculo', 'responsable', 'validado_por', 'traila'
    ).prefetch_related('fotos', 'audios', 'advertencias__creada_por')
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_serializer_class(self):
        if self.request.method == 'PATCH':
            return ValidarChecklistSerializer
        return ChecklistVehiculoSerializer

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsAuthenticated(), PuedeValidarChecklist()]
        return [IsAuthenticated()]


class FotoChecklistListView(APIView):
    permission_classes = [IsAuthenticated, PuedeCrearChecklist]

    def post(self, request, pk):
        checklist = get_object_or_404(ChecklistVehiculo, pk=pk)

        serializer = FotoChecklistSerializer(
            data=request.data,
            context={'checklist': checklist, 'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save(checklist=checklist, uploaded_by=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AdvertenciaChecklistCreateView(APIView):
    """POST /checklists/{id}/advertencias/ — el checklist siempre se valida aparte;
    esto solo deja una nota de advertencia para el responsable."""
    permission_classes = [IsAuthenticated, PuedeValidarChecklist]

    def post(self, request, pk):
        checklist = get_object_or_404(ChecklistVehiculo, pk=pk)

        serializer = AdvertenciaChecklistSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save(checklist=checklist, creada_por=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class FotoChecklistDeleteView(APIView):
    permission_classes = [IsAuthenticated, PuedeValidarChecklist]

    def delete(self, request, pk, foto_id):
        foto = get_object_or_404(FotoChecklist, pk=foto_id, checklist_id=pk)
        foto.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AudioChecklistListView(APIView):
    """POST /checklists/{id}/audios/ — sube una nota de voz estilo WhatsApp.

    Multipart/form-data con campos:
      - audio: archivo (webm/ogg/mp3/m4a/wav/mp4) ≤ 5 MB
      - duracion_segundos: int (opcional)
      - descripcion: str (opcional)
    """
    permission_classes = [IsAuthenticated, PuedeCrearChecklist]

    def post(self, request, pk):
        checklist = get_object_or_404(ChecklistVehiculo, pk=pk)
        serializer = AudioChecklistSerializer(
            data=request.data,
            context={'checklist': checklist, 'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save(checklist=checklist, uploaded_by=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AudioChecklistDeleteView(APIView):
    permission_classes = [IsAuthenticated, PuedeValidarChecklist]

    def delete(self, request, pk, audio_id):
        audio = get_object_or_404(AudioChecklist, pk=audio_id, checklist_id=pk)
        audio.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AlertaFlotaListView(generics.ListAPIView):
    serializer_class = AlertaFlotaSerializer
    permission_classes = [IsAuthenticated, PuedeVerAlertas]

    def get_queryset(self):
        qs = AlertaFlota.objects.select_related('vehiculo', 'resuelta_por')
        p = self.request.query_params

        vehiculo = p.get('vehiculo')
        tipo = p.get('tipo')
        activa = p.get('activa')
        resuelta = p.get('resuelta')

        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        if tipo:
            qs = qs.filter(tipo=tipo)
        if activa is not None:
            qs = qs.filter(activa=activa.lower() == 'true')
        if resuelta is not None:
            qs = qs.filter(resuelta=resuelta.lower() == 'true')

        return qs


class ResolverAlertaView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerAlertas]

    def patch(self, request, pk):
        alerta = get_object_or_404(AlertaFlota, pk=pk)
        serializer = ResolverAlertaSerializer(alerta, data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(AlertaFlotaSerializer(alerta, context={'request': request}).data)


class CambioAceiteListCreateView(generics.ListCreateAPIView):
    """GET/POST /cambios-aceite/ — bitácora manual de cambios de aceite por vehículo."""
    serializer_class = CambioAceiteSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeRegistrarCambioAceite()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = CambioAceite.objects.select_related('vehiculo', 'registrado_por')
        vehiculo = self.request.query_params.get('vehiculo')
        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        return qs

    def perform_create(self, serializer):
        serializer.save(registrado_por=self.request.user)


class MovimientoVehiculoListCreateView(generics.ListCreateAPIView):
    """GET/POST /movimientos/ — bitácora de movimientos de mantenimiento por vehículo."""
    serializer_class = MovimientoVehiculoSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeRegistrarCambioAceite()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = MovimientoVehiculo.objects.select_related('vehiculo', 'registrado_por').prefetch_related('piezas_usadas__producto')
        vehiculo = self.request.query_params.get('vehiculo')
        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        return qs

    def perform_create(self, serializer):
        serializer.save(registrado_por=self.request.user)


class MovimientoVehiculoCostoView(generics.RetrieveUpdateAPIView):
    """GET/PATCH /movimientos/{id}/ — captura o corrige costo, proveedor y factura de un mantenimiento."""
    queryset = MovimientoVehiculo.objects.all()
    serializer_class = MovimientoCostoSerializer
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsAuthenticated(), PuedeRegistrarCambioAceite()]
        return [IsAuthenticated()]


class PiezasTallerView(generics.ListAPIView):
    """GET /piezas-taller/?q=&vehiculo= — piezas de la ubicación Taller de Inventario con stock disponible.

    Con `vehiculo`: las ligadas a ese vehículo más las universales (sin ningún vehículo ligado)."""
    serializer_class = PiezaTallerSerializer
    permission_classes = [IsAuthenticated, PuedeRegistrarCambioAceite]

    def get_queryset(self):
        qs = Producto.objects.filter(
            activo=True, ubicacion__nombre=Ubicacion.Nombre.TALLER, stock_actual__gt=0,
        ).order_by('descripcion')
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(Q(descripcion__icontains=q) | Q(codigo__icontains=q))
        vehiculo = self.request.query_params.get('vehiculo')
        if vehiculo:
            qs = qs.filter(Q(vehiculos=vehiculo) | Q(vehiculos__isnull=True)).distinct()
        return qs


class ResumenFlotaView(APIView):
    """GET /resumen/ — para dashboard: vehículos activos, alertas activas, último checklist por vehículo."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        vehiculos_activos = Vehiculo.objects.filter(estado=Vehiculo.Estado.ACTIVO).count()
        alertas_activas = AlertaFlota.objects.filter(activa=True, resuelta=False).count()
        alertas_criticas = sum(
            1 for a in AlertaFlota.objects.filter(activa=True, resuelta=False).select_related('vehiculo')
            if AlertaFlotaSerializer(a).data['urgencia'] == 'critico'
        )

        hace_48h = timezone.now() - timezone.timedelta(hours=48)
        vehiculos_sin_checklist = Vehiculo.objects.filter(estado=Vehiculo.Estado.ACTIVO).exclude(
            checklists__fecha_hora__gte=hace_48h
        ).count()

        checklists_sin_validar = ChecklistVehiculo.objects.filter(validado=False).count()

        incidencias_total = ChecklistVehiculo.objects.filter(
            Q(incidencia_previa__gt='') | Q(incidencia_nueva__gt='')
        ).count()

        return Response({
            'vehiculos_activos': vehiculos_activos,
            'alertas_activas': alertas_activas,
            'alertas_criticas': alertas_criticas,
            'vehiculos_sin_checklist_48h': vehiculos_sin_checklist,
            'checklists_sin_validar': checklists_sin_validar,
            'incidencias_total': incidencias_total,
        })


class IncidenciaListView(APIView):
    """GET /incidencias/ — historial de incidencias reportadas en checklists.

    Devuelve los checklists que tengan texto en `incidencia_previa` o `incidencia_nueva`,
    con su vehículo, responsable, fotos de evidencia y advertencias.

    Query params:
      - vehiculo: id del vehículo
      - tipo: 'previa' (daños preexistentes al sacar) | 'nueva' (daños durante el uso)
      - fecha_desde, fecha_hasta: YYYY-MM-DD (filtra por `fecha_hora__date`)
    """
    permission_classes = [IsAuthenticated, PuedeVerIncidencias]

    def get(self, request):
        qs = ChecklistVehiculo.objects.select_related(
            'vehiculo', 'responsable', 'validado_por', 'traila'
        ).prefetch_related('fotos', 'audios', 'advertencias__creada_por').filter(
            Q(incidencia_previa__gt='') | Q(incidencia_nueva__gt='')
        )

        p = request.query_params
        vehiculo = p.get('vehiculo')
        tipo = p.get('tipo')
        fecha_desde = p.get('fecha_desde')
        fecha_hasta = p.get('fecha_hasta')

        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        if tipo == 'previa':
            qs = qs.filter(incidencia_previa__gt='')
        elif tipo == 'nueva':
            qs = qs.filter(incidencia_nueva__gt='')
        if fecha_desde:
            qs = qs.filter(fecha_hora__date__gte=fecha_desde)
        if fecha_hasta:
            qs = qs.filter(fecha_hora__date__lte=fecha_hasta)

        serializer = ChecklistVehiculoSerializer(qs, many=True, context={'request': request})
        return Response(serializer.data)


class MantenimientoTrailaListCreateView(generics.ListCreateAPIView):
    """GET /mantenimientos/?vehiculo=<id> · POST multipart: `vehiculo` + `fotos` (1+ archivos)."""
    serializer_class = MantenimientoTrailaSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeCrearChecklist()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = MantenimientoTraila.objects.select_related('vehiculo', 'responsable').prefetch_related('fotos')
        vehiculo = self.request.query_params.get('vehiculo')
        if vehiculo:
            qs = qs.filter(vehiculo_id=vehiculo)
        return qs

    def create(self, request, *args, **kwargs):
        archivos = request.FILES.getlist('fotos')
        if not archivos:
            return Response({'fotos': ['Sube al menos una foto del mantenimiento.']}, status=status.HTTP_400_BAD_REQUEST)
        if len(archivos) > MANTENIMIENTO_MAX_FOTOS:
            return Response(
                {'fotos': [f'El máximo es de {MANTENIMIENTO_MAX_FOTOS} fotos por mantenimiento.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = self.get_serializer(data={'vehiculo': request.data.get('vehiculo')})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            mantenimiento = serializer.save(responsable=request.user)
            for archivo in archivos:
                foto = FotoMantenimiento(mantenimiento=mantenimiento, foto=archivo, uploaded_by=request.user)
                foto.full_clean()  # valida que sea una imagen real
                foto.save()
        return Response(self.get_serializer(mantenimiento).data, status=status.HTTP_201_CREATED)
