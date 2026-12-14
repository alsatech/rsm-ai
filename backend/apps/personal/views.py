from datetime import timedelta

from django.db import IntegrityError
from django.db.models import Q, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .excel import generar_excel_plantilla, generar_excel_raya
from .models import (
    AbonoPrestamo, Capacitacion, DocumentoEmpleado, Empleado, EquipoEntregado, Familiar, Incidencia, Prestamo, Raya,
    RayaLinea, SolicitudVacaciones,
)
from .permissions import PuedeVerRH
from .serializers import (
    AbonoSerializer, CapacitacionSerializer, DocumentoSerializer, EmpleadoListSerializer, EmpleadoSerializer,
    EquipoSerializer, FamiliarSerializer, IncidenciaSerializer, PrestamoSerializer, RayaLineaSerializer,
    RayaSerializer, SolicitudVacacionesSerializer,
)
from .services import (
    ReglaNegocio, aprobar_solicitud, calcular_alertas, cancelar_solicitud, crear_raya, pagar_raya, reabrir_raya,
    resumen_vacaciones,
)


class BaseRHViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    archivo_field = None  # nombre del FileField descargable

    def get_queryset(self):
        qs = super().get_queryset()
        empleado = self.request.query_params.get('empleado')
        if empleado:
            qs = qs.filter(empleado_id=empleado)
        return qs

    def perform_create(self, serializer):
        campos = {f.name for f in serializer.Meta.model._meta.fields}
        if 'registrado_por' in campos:
            serializer.save(registrado_por=self.request.user)
        elif 'subido_por' in campos:
            serializer.save(subido_por=self.request.user)
        else:
            serializer.save()

    @action(detail=True, methods=['get'], url_path='archivo')
    def archivo(self, request, pk=None):
        """Descarga autenticada: los archivos de RH nunca se sirven por una URL pública."""
        obj = self.get_object()
        f = getattr(obj, self.archivo_field or '', None)
        if not f:
            raise Http404
        return FileResponse(f.open('rb'), as_attachment=False)


class EmpleadoViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    queryset = Empleado.objects.prefetch_related('prestamos__abonos')

    def get_serializer_class(self):
        return EmpleadoListSerializer if self.action == 'list' else EmpleadoSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('estatus'):
            qs = qs.filter(estatus=p['estatus'])
        if p.get('q'):
            qs = qs.filter(Q(nombre__icontains=p['q']) | Q(puesto__icontains=p['q']) | Q(area__icontains=p['q']))
        return qs

    def destroy(self, request, *args, **kwargs):
        emp = self.get_object()
        if emp.prestamos.exists():
            return Response(
                {'detail': 'Este empleado tiene préstamos registrados; márcalo como baja en lugar de eliminarlo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def baja(self, request, pk=None):
        emp = self.get_object()
        fecha = parse_date(str(request.data.get('fecha_baja') or '')) if request.data.get('fecha_baja') else timezone.localdate()
        if fecha is None:
            return Response({'fecha_baja': 'Fecha inválida (usa AAAA-MM-DD).'}, status=status.HTTP_400_BAD_REQUEST)
        emp.estatus = Empleado.Estatus.BAJA
        emp.fecha_baja = fecha
        emp.motivo_baja = request.data.get('motivo_baja', '')
        emp.save()
        return Response(EmpleadoSerializer(emp, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def reactivar(self, request, pk=None):
        emp = self.get_object()
        emp.estatus = Empleado.Estatus.ACTIVO
        emp.fecha_baja = None
        emp.motivo_baja = ''
        emp.save()
        return Response(EmpleadoSerializer(emp, context={'request': request}).data)


class FamiliarViewSet(BaseRHViewSet):
    queryset = Familiar.objects.all()
    serializer_class = FamiliarSerializer


class DocumentoViewSet(BaseRHViewSet):
    queryset = DocumentoEmpleado.objects.all()
    serializer_class = DocumentoSerializer
    archivo_field = 'archivo'


class IncidenciaViewSet(BaseRHViewSet):
    queryset = Incidencia.objects.select_related('empleado')
    serializer_class = IncidenciaSerializer
    archivo_field = 'archivo'

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('tipo'):
            qs = qs.filter(tipo=p['tipo'])
        if p.get('desde'):
            qs = qs.filter(fecha_inicio__gte=p['desde'])
        if p.get('hasta'):
            qs = qs.filter(fecha_inicio__lte=p['hasta'])
        return qs


class CapacitacionViewSet(BaseRHViewSet):
    queryset = Capacitacion.objects.all()
    serializer_class = CapacitacionSerializer
    archivo_field = 'constancia'


class EquipoViewSet(BaseRHViewSet):
    queryset = EquipoEntregado.objects.all()
    serializer_class = EquipoSerializer


class PrestamoViewSet(BaseRHViewSet):
    queryset = Prestamo.objects.select_related('empleado').prefetch_related('abonos')
    serializer_class = PrestamoSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get('estatus'):
            qs = qs.filter(estatus=self.request.query_params['estatus'])
        return qs

    def destroy(self, request, *args, **kwargs):
        if self.get_object().abonos.exists():
            return Response({'detail': 'El préstamo ya tiene abonos; cancélalo en lugar de eliminarlo.'},
                            status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def cancelar(self, request, pk=None):
        p = self.get_object()
        p.estatus = Prestamo.Estatus.CANCELADO
        p.save(update_fields=['estatus'])
        return Response(self.get_serializer(p).data)

    @action(detail=False, methods=['get'])
    def semana(self, request):
        """Descuentos que toca aplicar en la semana: un renglón por préstamo activo con su descuento
        (tope = saldo). Es solo la lista para nómina; el descuento se registra con POST /abonos/."""
        activos = self.get_queryset().filter(estatus=Prestamo.Estatus.ACTIVO)
        filas = [{
            'prestamo': p.id, 'empleado': p.empleado_id, 'empleado_nombre': p.empleado.nombre,
            'descuento': min(p.descuento_semanal, p.saldo), 'saldo': p.saldo,
        } for p in activos]
        return Response({'total': sum(f['descuento'] for f in filas), 'descuentos': filas})


class AbonoViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    queryset = AbonoPrestamo.objects.select_related('prestamo')
    serializer_class = AbonoSerializer
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get('prestamo'):
            qs = qs.filter(prestamo_id=self.request.query_params['prestamo'])
        return qs

    def perform_destroy(self, instance):
        prestamo = instance.prestamo
        instance.delete()
        prestamo.actualizar_estatus()


class ResumenRHView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerRH]

    def get(self, request):
        activos = Empleado.objects.filter(estatus=Empleado.Estatus.ACTIVO)
        prestamos = Prestamo.objects.filter(estatus=Prestamo.Estatus.ACTIVO).prefetch_related('abonos')
        return Response({
            'activos': activos.count(),
            'bajas': Empleado.objects.filter(estatus=Empleado.Estatus.BAJA).count(),
            'saldo_prestamos': sum((p.saldo for p in prestamos), 0),
            'alertas': calcular_alertas(),
        })


class ExportarPlantillaView(APIView):
    permission_classes = [IsAuthenticated, PuedeVerRH]

    def get(self, request):
        qs = Empleado.objects.prefetch_related('prestamos__abonos')
        if request.query_params.get('estatus'):
            qs = qs.filter(estatus=request.query_params['estatus'])
        resp = HttpResponse(
            generar_excel_plantilla(qs),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        resp['Content-Disposition'] = f'attachment; filename="plantilla-rsm-{timezone.localdate()}.xlsx"'
        return resp


def _error(e):
    return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class VacacionesViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    queryset = SolicitudVacaciones.objects.select_related('empleado')
    serializer_class = SolicitudVacacionesSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get('empleado'):
            qs = qs.filter(empleado_id=p['empleado'])
        if p.get('estatus'):
            qs = qs.filter(estatus=p['estatus'])
        return qs

    def create(self, request, *args, **kwargs):
        resp = super().create(request, *args, **kwargs)
        if str(request.data.get('aprobar', '')).lower() in ('1', 'true'):
            try:
                aprobar_solicitud(SolicitudVacaciones.objects.get(pk=resp.data['id']), request.user)
            except ReglaNegocio as e:
                return _error(e)
            resp.data = self.get_serializer(SolicitudVacaciones.objects.get(pk=resp.data['id'])).data
        return resp

    @action(detail=True, methods=['post'])
    def aprobar(self, request, pk=None):
        try:
            sol = aprobar_solicitud(self.get_object(), request.user)
        except ReglaNegocio as e:
            return _error(e)
        return Response(self.get_serializer(sol).data)

    @action(detail=True, methods=['post'])
    def rechazar(self, request, pk=None):
        sol = self.get_object()
        if sol.estatus != SolicitudVacaciones.Estatus.PENDIENTE:
            return _error('Solo se pueden rechazar solicitudes pendientes.')
        sol.estatus = SolicitudVacaciones.Estatus.RECHAZADA
        sol.motivo_rechazo = str(request.data.get('motivo_rechazo', ''))[:300]
        sol.resuelta_por, sol.resuelta_en = request.user, timezone.now()
        sol.save()
        return Response(self.get_serializer(sol).data)

    @action(detail=True, methods=['post'])
    def cancelar(self, request, pk=None):
        try:
            sol = cancelar_solicitud(self.get_object())
        except ReglaNegocio as e:
            return _error(e)
        return Response(self.get_serializer(sol).data)

    @action(detail=False, methods=['get'])
    def calendario(self, request):
        """Vacaciones aprobadas que tocan el rango (por defecto, de hoy a 90 días)."""
        hoy = timezone.localdate()
        desde = parse_date(request.query_params.get('desde', '')) or hoy
        hasta = parse_date(request.query_params.get('hasta', '')) or hoy + timedelta(days=90)
        qs = self.get_queryset().filter(estatus='aprobada', fecha_inicio__lte=hasta, fecha_fin__gte=desde).order_by('fecha_inicio')
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=False, methods=['get'])
    def saldos(self, request):
        """Saldo de vacaciones de cada empleado activo."""
        filas = []
        for e in Empleado.objects.filter(estatus=Empleado.Estatus.ACTIVO):
            r = resumen_vacaciones(e)
            pendientes = e.solicitudes_vacaciones.filter(estatus='pendiente').aggregate(t=Sum('dias'))['t'] or 0
            filas.append({'empleado': e.id, 'empleado_nombre': e.nombre, 'resumen': r, 'pendientes': pendientes})
        return Response(filas)


class RayaViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    queryset = Raya.objects.prefetch_related('lineas__empleado', 'lineas__empleado__prestamos__abonos')
    serializer_class = RayaSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            raya = crear_raya(ser.validated_data['fecha_inicio'], ser.validated_data['fecha_fin'],
                              ser.validated_data.get('notas', ''), request.user)
        except ReglaNegocio as e:
            return _error(e)
        except IntegrityError:
            return _error('Ya existe una raya que empieza en esa fecha.')
        return Response(self.get_serializer(raya).data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        if self.get_object().estatus != Raya.Estatus.BORRADOR:
            return _error('No se puede eliminar una raya pagada; reábrela primero.')
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def pagar(self, request, pk=None):
        fecha = parse_date(str(request.data.get('fecha_pago', ''))) or timezone.localdate()
        try:
            raya = pagar_raya(self.get_object(), fecha)
        except ReglaNegocio as e:
            return _error(e)
        return Response(self.get_serializer(self.get_queryset().get(pk=raya.pk)).data)

    @action(detail=True, methods=['post'])
    def reabrir(self, request, pk=None):
        try:
            raya = reabrir_raya(self.get_object())
        except ReglaNegocio as e:
            return _error(e)
        return Response(self.get_serializer(self.get_queryset().get(pk=raya.pk)).data)

    @action(detail=True, methods=['get'])
    def exportar(self, request, pk=None):
        raya = self.get_object()
        resp = HttpResponse(generar_excel_raya(raya),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="raya-{raya.fecha_inicio}.xlsx"'
        return resp


class RayaLineaViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PuedeVerRH]
    queryset = RayaLinea.objects.select_related('empleado', 'raya').prefetch_related('empleado__prestamos__abonos')
    serializer_class = RayaLineaSerializer
    http_method_names = ['post', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        if self.get_object().raya.estatus != Raya.Estatus.BORRADOR:
            return _error('La raya ya está pagada; reábrela para editarla.')
        return super().destroy(request, *args, **kwargs)
