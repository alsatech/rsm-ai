import json
import re
from decimal import Decimal, InvalidOperation

from django.db import models, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.facturacion.services import crear_factura_desde_compra
from apps.hidraulica.models import Generador

from .clasificacion_abc import calcular_clasificacion_abc
from .models import (
    CategoriaInventario,
    Compra,
    EnvioMaterial,
    FotoEnvio,
    GrupoMaterial,
    ItemRecepcion,
    MovimientoInventario,
    PersonaReserva,
    Producto,
    RecepcionMaterial,
    RelacionCompras,
    ReporteFaltanteDanio,
    SolicitudMaterial,
    Ubicacion,
)
from .permissions import (
    PuedeAutorizarSolicitud,
    PuedeCerrarResguardo,
    PuedeCrearSolicitud,
    PuedeDarEntradaRecepcion,
    PuedeEditarSolicitud,
    PuedeGestionarCatalogo,
    PuedeGestionarClasificacionABC,
    PuedeGestionarRelacionCompras,
    PuedeRegistrarCompra,
    PuedeRegistrarEnvio,
    PuedeRegistrarMovimiento,
    PuedeRegistrarRecepcion,
    PuedeReportarFaltante,
    PuedeResolverReporte,
    PuedeValidarMovimiento,
    PuedeVerAlertas,
    PuedeVerReportesCompletos,
    ROLES_REPORTES_COMPLETOS,
)
from .reportes import (
    SECCIONES_HISTORIAL,
    calcular_existencias,
    calcular_lista_compras,
    generar_pdf_historial,
    generar_pdf_lista_compras,
    generar_pdf_reporte_diario,
)
from .serializers import (
    AutorizarSolicitudSerializer,
    CancelarMovimientoSerializer,
    CategoriaInventarioSerializer,
    CerrarResguardoSerializer,
    CompraSerializer,
    EnvioMaterialSerializer,
    GeneradorResumenSerializer,
    GrupoMaterialSerializer,
    MovimientoInventarioSerializer,
    PersonaReservaSerializer,
    ProductoSerializer,
    RecepcionMaterialSerializer,
    RechazarSolicitudSerializer,
    RelacionComprasSerializer,
    ReporteFaltanteDanioSerializer,
    ResolverReporteSerializer,
    SolicitudMaterialSerializer,
    UbicacionSerializer,
)


class CategoriaInventarioListView(generics.ListAPIView):
    serializer_class = CategoriaInventarioSerializer
    queryset = CategoriaInventario.objects.all()
    permission_classes = [IsAuthenticated]


class UbicacionListView(generics.ListAPIView):
    serializer_class = UbicacionSerializer
    queryset = Ubicacion.objects.all()
    permission_classes = [IsAuthenticated]


class PersonaReservaListCreateView(generics.ListCreateAPIView):
    """GET /personal/ — personal activo, para elegir quién sacó alimentos.
    POST /personal/ — alta (Inventario/Administrador/Superadmin)."""

    serializer_class = PersonaReservaSerializer
    queryset = PersonaReserva.objects.filter(activo=True)

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeGestionarCatalogo()]
        return [IsAuthenticated()]


class GrupoMaterialListCreateView(generics.ListCreateAPIView):
    serializer_class = GrupoMaterialSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeGestionarCatalogo()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = GrupoMaterial.objects.select_related('ubicacion', 'creado_por').prefetch_related('productos')
        ubicacion = self.request.query_params.get('ubicacion')
        if ubicacion:
            qs = qs.filter(ubicacion_id=ubicacion)
        return qs


class GrupoMaterialDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = GrupoMaterial.objects.select_related('ubicacion', 'creado_por').prefetch_related('productos')
    serializer_class = GrupoMaterialSerializer

    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAuthenticated()]
        return [IsAuthenticated(), PuedeGestionarCatalogo()]


class ProductoListCreateView(generics.ListCreateAPIView):
    serializer_class = ProductoSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeGestionarCatalogo()]
        return [IsAuthenticated()]

    def create(self, request, *args, **kwargs):
        try:
            return super().create(request, *args, **kwargs)
        except ValidationError as exc:
            codigo = str(request.data.get('codigo', ''))
            if isinstance(exc.detail, dict) and 'codigo' in exc.detail:
                existente = Producto.objects.filter(codigo=codigo).first()
                if existente:
                    exc.detail['producto_existente'] = {'id': existente.id, 'activo': existente.activo}
            raise

    def get_queryset(self):
        qs = Producto.objects.select_related('categoria', 'ubicacion', 'grupo').prefetch_related('vehiculos')
        p = self.request.query_params

        categoria = p.get('categoria')
        ubicacion = p.get('ubicacion')
        grupo = p.get('grupo')
        activo = p.get('activo')
        stock_bajo = p.get('stock_bajo')
        q = p.get('q')

        if categoria:
            qs = qs.filter(categoria_id=categoria)
        if ubicacion:
            qs = qs.filter(ubicacion_id=ubicacion)
        if grupo:
            qs = qs.filter(grupo_id=grupo)
        if p.get('sin_grupo', '').lower() == 'true':
            qs = qs.filter(grupo__isnull=True)
        if activo is not None:
            qs = qs.filter(activo=activo.lower() == 'true')
        if stock_bajo is not None and stock_bajo.lower() == 'true':
            qs = qs.filter(stock_minimo__gt=0, stock_actual__lte=models.F('stock_minimo'))
        if q:
            qs = qs.filter(models.Q(codigo__icontains=q) | models.Q(descripcion__icontains=q))

        return qs


class ReactivarProductoView(APIView):
    """POST /productos/{id}/reactivar/ — revierte la baja lógica de un producto (sigue en su
    ubicación, con su stock e historial). Útil cuando se intenta dar de alta un código que
    pertenece a un producto dado de baja."""

    permission_classes = [IsAuthenticated, PuedeGestionarCatalogo]

    def post(self, request, pk):
        producto = get_object_or_404(Producto, pk=pk)
        if not producto.activo:
            producto.activo = True
            producto.save(update_fields=['activo'])
        return Response(ProductoSerializer(producto).data)


CAMPOS_CLASIFICACION_ABC = {'costo_unitario', 'criticidad'}


class SiguienteCodigoProductoView(APIView):
    """GET /productos/siguiente-codigo/?ubicacion=<id> — sugiere el siguiente código libre de la
    serie de esa ubicación (AL-001, HNG-001…). Solo es una sugerencia: el alta valida que el
    código lleve el prefijo de la ubicación."""

    permission_classes = [IsAuthenticated, PuedeGestionarCatalogo]

    def get(self, request):
        ubicacion = get_object_or_404(Ubicacion, pk=request.query_params.get('ubicacion'))
        if not ubicacion.prefijo:
            return Response(
                {'ubicacion': 'Esta ubicación no tiene prefijo de código.'}, status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({'prefijo': ubicacion.prefijo, 'siguiente_codigo': ubicacion.siguiente_codigo()})


class ProductoDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Producto.objects.select_related('categoria', 'ubicacion').prefetch_related('vehiculos')
    serializer_class = ProductoSerializer

    def get_permissions(self):
        if self.request.method == 'PATCH':
            campos_enviados = set(self.request.data.keys())
            if campos_enviados and campos_enviados.issubset(CAMPOS_CLASIFICACION_ABC):
                return [IsAuthenticated(), PuedeGestionarClasificacionABC()]
            return [IsAuthenticated(), PuedeGestionarCatalogo()]
        if self.request.method == 'DELETE':
            return [IsAuthenticated(), PuedeGestionarCatalogo()]
        return [IsAuthenticated()]

    def perform_destroy(self, instance):
        # Baja lógica: hay movimientos (entradas/salidas) con FK protegida al producto, así
        # que no se puede borrar en duro. activo=False lo saca de su ubicación y del
        # inventario general (ambos listados filtran activo=True).
        instance.activo = False
        instance.save(update_fields=['activo'])


class AjustarStockView(APIView):
    """POST /productos/{id}/ajustar-stock/ — corrección manual del stock (conteo físico
    distinto al del sistema, mermas, etc.). A diferencia de PATCH /productos/{id}/, que no
    permite tocar stock_actual, aquí se exige un motivo y se deja un MovimientoInventario
    tipo 'ajuste' para que la corrección quede en el historial del producto."""

    permission_classes = [IsAuthenticated, PuedeGestionarCatalogo]

    def post(self, request, pk):
        producto = get_object_or_404(Producto, pk=pk)
        motivo = (request.data.get('motivo') or '').strip()
        if not motivo:
            return Response({'motivo': 'Indica por qué cambia el stock.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            stock_nuevo = Decimal(str(request.data.get('stock_nuevo')))
        except (InvalidOperation, TypeError):
            return Response({'stock_nuevo': 'Indica el stock correcto.'}, status=status.HTTP_400_BAD_REQUEST)

        if stock_nuevo < 0:
            return Response({'stock_nuevo': 'El stock no puede ser negativo.'}, status=status.HTTP_400_BAD_REQUEST)

        stock_anterior = producto.stock_actual
        if stock_nuevo == stock_anterior:
            return Response({'stock_nuevo': 'El stock no cambió.'}, status=status.HTTP_400_BAD_REQUEST)

        producto.stock_actual = stock_nuevo
        producto.save(update_fields=['stock_actual', 'updated_at'])

        movimiento = MovimientoInventario.objects.create(
            producto=producto,
            tipo=MovimientoInventario.Tipo.AJUSTE,
            cantidad=abs(stock_nuevo - stock_anterior),
            stock_anterior=stock_anterior,
            stock_resultante=stock_nuevo,
            responsable=request.user,
            uso_descripcion=motivo,
            fecha_movimiento=timezone.localdate(),
            validado=True,
            validado_por=request.user,
        )
        return Response(
            MovimientoInventarioSerializer(movimiento, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class GeneradorResumenListView(generics.ListAPIView):
    """GET /generadores/ — lista mínima de los generadores de Hidráulica (id + nombre), solo
    para poblar el selector de destino en salidas de combustible. No reutilizamos el endpoint
    de Hidráulica porque su permiso excluye al rol 'inventario'."""

    queryset = Generador.objects.all()
    serializer_class = GeneradorResumenSerializer
    permission_classes = [IsAuthenticated]


class RecalcularClasificacionABCView(APIView):
    """POST /productos/clasificacion-abc/recalcular/ — recalcula clase/score ABC de
    todos los productos activos y los persiste."""

    permission_classes = [IsAuthenticated, PuedeGestionarClasificacionABC]

    def post(self, request):
        productos = calcular_clasificacion_abc()
        serializer = ProductoSerializer(productos, many=True, context={'request': request})
        return Response({
            'total_productos': len(productos),
            'calculado_en': timezone.now(),
            'productos': serializer.data,
        })


class ProductoMovimientosView(APIView):
    """GET /productos/{id}/movimientos/ — historial del producto, más reciente primero."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        producto = get_object_or_404(Producto, pk=pk)
        movimientos = producto.movimientos.select_related(
            'producto', 'responsable', 'validado_por', 'compra', 'retirado_por',
        )
        if request.user.rol not in ROLES_REPORTES_COMPLETOS:
            movimientos = movimientos.filter(responsable=request.user)
        serializer = MovimientoInventarioSerializer(movimientos, many=True, context={'request': request})
        return Response(serializer.data)


def _fecha_param(valor, campo):
    try:
        fecha = parse_date(valor)
    except ValueError:  # formato correcto pero fecha imposible, ej. 2026-02-30
        fecha = None
    if fecha is None:
        raise ValidationError({campo: 'Fecha inválida, usa formato YYYY-MM-DD.'})
    return fecha


def _ubicacion_param(request):
    """Ubicación pedida en ?ubicacion=, o None si se piden todas."""
    valor = request.query_params.get('ubicacion')
    if not valor:
        return None
    if not valor.isdigit():
        raise ValidationError({'ubicacion': 'Ubicación inválida.'})
    return get_object_or_404(Ubicacion, pk=valor)


class MovimientoListCreateView(generics.ListCreateAPIView):
    serializer_class = MovimientoInventarioSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeRegistrarMovimiento()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = MovimientoInventario.objects.select_related(
            'producto__categoria', 'producto__ubicacion', 'responsable', 'validado_por', 'compra', 'retirado_por',
        )
        user = self.request.user

        if user.rol in ROLES_REPORTES_COMPLETOS:
            pass  # ven todos los movimientos
        else:
            qs = qs.filter(responsable=user)

        p = self.request.query_params
        producto = p.get('producto')
        tipo = p.get('tipo')
        responsable = p.get('responsable')
        fecha = p.get('fecha')
        ubicacion = p.get('ubicacion')
        validado = p.get('validado')
        en_resguardo = p.get('en_resguardo')
        resguardo_cerrado = p.get('resguardo_cerrado')

        if producto:
            qs = qs.filter(producto_id=producto)
        if tipo:
            qs = qs.filter(tipo=tipo)
        if responsable:
            qs = qs.filter(responsable_id=responsable)
        if fecha:
            qs = qs.filter(fecha_movimiento=fecha)
        for param, lookup in (('desde', 'fecha_movimiento__gte'), ('hasta', 'fecha_movimiento__lte')):
            if p.get(param):
                qs = qs.filter(**{lookup: _fecha_param(p[param], param)})
        if ubicacion:
            # Filtra por la ubicación ACTUAL del producto (no hay snapshot histórico de
            # ubicación por movimiento) — suficiente para lo que se pidió: ver qué entró/salió
            # de una bodega concreta a partir de lo que hoy vive ahí.
            qs = qs.filter(producto__ubicacion_id=ubicacion)
        if validado is not None:
            qs = qs.filter(validado=validado.lower() == 'true')
        if en_resguardo is not None:
            qs = qs.filter(en_resguardo=en_resguardo.lower() == 'true')
        if resguardo_cerrado is not None:
            qs = qs.filter(resguardo_cerrado=resguardo_cerrado.lower() == 'true')

        return qs


class MovimientoDetailView(generics.RetrieveUpdateAPIView):
    queryset = MovimientoInventario.objects.select_related('producto', 'responsable', 'validado_por')
    serializer_class = MovimientoInventarioSerializer

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsAuthenticated(), PuedeValidarMovimiento()]
        return [IsAuthenticated()]


class CancelarMovimientoView(APIView):
    """PATCH /movimientos/{id}/cancelar/ — Yajaira/Superadmin cancelan una salida mal
    capturada por Campo (o por ellos mismos); revierte el stock al valor anterior."""

    permission_classes = [IsAuthenticated, PuedeValidarMovimiento]

    def patch(self, request, pk):
        movimiento = get_object_or_404(MovimientoInventario, pk=pk)
        serializer = CancelarMovimientoSerializer(
            movimiento, data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(MovimientoInventarioSerializer(movimiento, context={'request': request}).data)


class CerrarResguardoView(APIView):
    """PATCH /movimientos/{id}/cerrar-resguardo/ — cierra una salida 'guardada para después'
    marcando si el material se usó o regresó a inventario. Campo solo puede cerrar su propio
    resguardo; Inventario/Administrador/Superadmin pueden cerrar cualquiera (mismos roles que
    ya ven todos los movimientos, ver ROLES_REPORTES_COMPLETOS)."""

    permission_classes = [IsAuthenticated, PuedeCerrarResguardo]

    def patch(self, request, pk):
        movimiento = get_object_or_404(MovimientoInventario, pk=pk)
        if request.user.rol == 'campo' and movimiento.responsable_id != request.user.id:
            return Response(
                {'detail': 'Solo puedes cerrar los resguardos que tú registraste.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = CerrarResguardoSerializer(
            movimiento, data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(MovimientoInventarioSerializer(movimiento, context={'request': request}).data)


class AlertasStockView(generics.ListAPIView):
    """GET /alertas-stock/ — productos con stock_actual <= stock_minimo (stock_minimo > 0)."""
    serializer_class = ProductoSerializer
    permission_classes = [IsAuthenticated, PuedeVerAlertas]

    def get_queryset(self):
        return Producto.objects.filter(
            activo=True, stock_minimo__gt=0, stock_actual__lte=models.F('stock_minimo'),
        ).select_related('categoria', 'ubicacion')


class ResumenInventarioView(APIView):
    """GET /resumen/ — para dashboard: total productos, alertas activas, movimientos del día."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        hoy = timezone.localdate()

        total_productos = Producto.objects.filter(activo=True).count()
        alertas_stock = Producto.objects.filter(
            activo=True, stock_minimo__gt=0, stock_actual__lte=models.F('stock_minimo'),
        ).count()
        movimientos_hoy = MovimientoInventario.objects.filter(fecha_movimiento=hoy).count()

        return Response({
            'total_productos': total_productos,
            'alertas_stock': alertas_stock,
            'movimientos_hoy': movimientos_hoy,
        })


class ReporteDiarioView(APIView):
    """GET /reporte-diario/?fecha=YYYY-MM-DD — genera el PDF del corte del día (por comprar,
    entradas, salidas, inventario actualizado) para que Yajaira lo descargue y lo reenvíe por
    correo manualmente a DG/GP/GDA. Sin envío automático: es un flujo manual a propósito."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        fecha_str = request.query_params.get('fecha')
        fecha = parse_date(fecha_str) if fecha_str else timezone.localdate()
        if fecha_str and fecha is None:
            return Response({'fecha': 'Fecha inválida, usa formato YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)

        pdf_bytes = generar_pdf_reporte_diario(fecha, request)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="reporte_inventario_{fecha.isoformat()}.pdf"'
        return response


class ListaComprasFilasView(APIView):
    """GET /lista-compras/filas/?desde=&hasta= — las mismas filas del PDF en JSON, para que
    Yajaira marque cuáles no se van a comprar antes de descargarlo."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        desde, hasta, errores = _rango_lista_compras(request)
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        return Response(calcular_lista_compras(desde, hasta))


def _rango_lista_compras(request):
    """Regresa (desde, hasta, errores). Si falta `hasta` usa hoy; si falta `desde`, usa `hasta`."""
    errores = {}
    valores = {}
    for campo, defecto in (('hasta', timezone.localdate()), ('desde', None)):
        crudo = request.query_params.get(campo)
        if crudo:
            try:
                valores[campo] = _fecha_param(crudo, campo)
            except ValidationError:
                errores[campo] = 'Fecha inválida, usa formato YYYY-MM-DD.'
        else:
            valores[campo] = defecto
    if errores:
        return None, None, errores
    hasta = valores['hasta']
    desde = valores['desde'] or hasta
    if desde > hasta:
        return None, None, {'desde': 'La fecha inicial no puede ser posterior a la final.'}
    return desde, hasta, None


class ListaComprasView(APIView):
    """GET /lista-compras/?desde=YYYY-MM-DD&hasta=YYYY-MM-DD&excluidos=1,2 — PDF de lo que hay
    que comprar en Alacena (stock mínimo − existencia al cierre de `hasta`). `excluidos` son los
    ids de producto marcados como "no se comprará": salen en rojo."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        desde, hasta, errores = _rango_lista_compras(request)
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        try:
            excluidos = {int(i) for i in request.query_params.get('excluidos', '').split(',') if i}
        except ValueError:
            return Response({'excluidos': 'Lista de productos inválida.'}, status=status.HTTP_400_BAD_REQUEST)

        response = HttpResponse(
            generar_pdf_lista_compras(desde, hasta, excluidos), content_type='application/pdf',
        )
        response['Content-Disposition'] = f'attachment; filename="lista_compras_alacena_{desde.isoformat()}_{hasta.isoformat()}.pdf"'
        return response


class ExistenciasView(APIView):
    """GET /historial/existencias/?hasta=YYYY-MM-DD&ubicacion=id — existencia de cada producto
    al cierre de `hasta` (hoy si se omite)."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        hasta_str = request.query_params.get('hasta')
        hasta = _fecha_param(hasta_str, 'hasta') if hasta_str else timezone.localdate()
        ubicacion = _ubicacion_param(request)
        return Response(calcular_existencias(hasta, ubicacion.id if ubicacion else None))


class HistorialPDFView(APIView):
    """GET /historial/pdf/?desde=&hasta=&secciones=entrada,salida,ajuste,existencias&ubicacion=id
    — PDF por rango de fechas con las secciones elegidas (todas si se omite `secciones`)."""
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request):
        desde, hasta, errores = _rango_lista_compras(request)
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        crudo = request.query_params.get('secciones')
        secciones = set(crudo.split(',')) if crudo else set(SECCIONES_HISTORIAL)
        if not secciones <= set(SECCIONES_HISTORIAL):
            return Response({'secciones': 'Sección inválida.'}, status=status.HTTP_400_BAD_REQUEST)

        response = HttpResponse(
            generar_pdf_historial(desde, hasta, secciones, _ubicacion_param(request), request),
            content_type='application/pdf',
        )
        response['Content-Disposition'] = (
            f'attachment; filename="inventario_{desde.isoformat()}_{hasta.isoformat()}.pdf"'
        )
        return response


def _parse_items_json(raw):
    """Convierte el campo 'items' (string JSON en multipart, o lista en JSON) a una lista de dicts."""
    if raw is None:
        return None, 'Debes incluir al menos un ítem.'
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return None, 'El campo "items" no es un JSON válido.'
    if not isinstance(raw, list) or not raw:
        return None, 'Debes incluir al menos un ítem.'
    return raw, None


def _to_decimal(value, campo):
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError(f'"{campo}" debe ser un número válido.')
    if decimal_value <= 0:
        raise ValueError(f'"{campo}" debe ser mayor a cero.')
    return decimal_value


# Mismo tope/formatos que AudioChecklistSerializer.validate_audio de apps.flota — la nota de
# voz de recepción usa el mismo componente de grabación en el frontend.
_AUDIO_MAX_BYTES = 5 * 1024 * 1024
_AUDIO_EXTS = ('.webm', '.ogg', '.mp3', '.m4a', '.wav', '.mp4')


def _validar_audio(archivo):
    if archivo.size > _AUDIO_MAX_BYTES:
        return f'El audio pesa {archivo.size / 1024 / 1024:.1f} MB; el máximo permitido es 5 MB.'
    nombre = (archivo.name or '').lower()
    if not nombre.endswith(_AUDIO_EXTS):
        return f'Formato de audio no soportado ({nombre}). Usa webm, ogg, mp3, m4a, wav o mp4.'
    return None


class SolicitudListCreateView(generics.ListCreateAPIView):
    serializer_class = SolicitudMaterialSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeCrearSolicitud()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = SolicitudMaterial.objects.select_related(
            'solicitante', 'created_by', 'autorizado_por'
        ).prefetch_related('items')
        p = self.request.query_params

        estado = p.get('estado')
        area = p.get('area')
        solicitante = p.get('solicitante')

        if estado:
            # Acepta uno o varios estados separados por coma (ej. "enviada_rancho,recibida_parcial"
            # para la pantalla de recepción de Campo, que necesita ambos a la vez).
            qs = qs.filter(estado__in=[e for e in estado.split(',') if e])
        if area:
            qs = qs.filter(area=area)
        if solicitante:
            qs = qs.filter(solicitante_id=solicitante)

        return qs


class SolicitudDetailView(generics.RetrieveUpdateAPIView):
    queryset = SolicitudMaterial.objects.select_related(
        'solicitante', 'created_by', 'autorizado_por'
    ).prefetch_related('items')
    serializer_class = SolicitudMaterialSerializer

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsAuthenticated(), PuedeEditarSolicitud()]
        return [IsAuthenticated()]


class AutorizarSolicitudView(APIView):
    permission_classes = [IsAuthenticated, PuedeAutorizarSolicitud]

    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        if solicitud.estado != SolicitudMaterial.Estado.ENVIADA:
            return Response(
                {'detail': 'Solo se pueden autorizar solicitudes en estado "enviada".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = AutorizarSolicitudSerializer(
            solicitud, data=request.data, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(SolicitudMaterialSerializer(solicitud).data)


class RechazarSolicitudView(APIView):
    permission_classes = [IsAuthenticated, PuedeAutorizarSolicitud]

    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        if solicitud.estado != SolicitudMaterial.Estado.ENVIADA:
            return Response(
                {'detail': 'Solo se pueden rechazar solicitudes en estado "enviada".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = RechazarSolicitudSerializer(
            solicitud, data=request.data, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(SolicitudMaterialSerializer(solicitud).data)


class EnviarSolicitudView(APIView):
    """POST /solicitudes/{id}/enviar/ — registra el EnvioMaterial (Erik: 'Registrar envío')."""

    permission_classes = [IsAuthenticated, PuedeRegistrarEnvio]

    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial.objects.prefetch_related('items'), pk=pk)
        if solicitud.estado not in (SolicitudMaterial.Estado.AUTORIZADA, SolicitudMaterial.Estado.EN_COMPRA):
            return Response(
                {'detail': 'Solo se puede registrar el envío de solicitudes autorizadas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        items, error = _parse_items_json(request.data.get('items'))
        if error:
            return Response({'items': error}, status=status.HTTP_400_BAD_REQUEST)

        fotos = request.FILES.getlist('fotos')
        if not (1 <= len(fotos) <= 4):
            return Response(
                {'fotos': 'Sube entre 1 y 4 fotos de evidencia de salida.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        items_por_id = {item.id: item for item in solicitud.items.all()}
        actualizaciones = []
        for item_data in items:
            try:
                item_id = int(item_data.get('item_solicitud'))
                item = items_por_id[item_id]
                cantidad = _to_decimal(item_data.get('cantidad_enviada'), 'cantidad_enviada')
            except (TypeError, ValueError, KeyError):
                return Response(
                    {'items': 'Cada ítem debe referenciar un "item_solicitud" válido de esta solicitud y una "cantidad_enviada" numérica mayor a cero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            actualizaciones.append((item, cantidad))

        envio = EnvioMaterial.objects.create(
            solicitud=solicitud,
            enviado_por=request.user,
            vehiculo=request.data.get('vehiculo', ''),
            notas_envio=request.data.get('notas_envio', ''),
        )

        for item, cantidad in actualizaciones:
            item.cantidad_enviada = cantidad
            item.save(update_fields=['cantidad_enviada'])

        for foto in fotos:
            FotoEnvio.objects.create(envio=envio, foto=foto, momento=FotoEnvio.Momento.SALIDA, uploaded_by=request.user)

        solicitud.estado = SolicitudMaterial.Estado.ENVIADA_RANCHO
        solicitud.save(update_fields=['estado', 'updated_at'])

        return Response(
            EnvioMaterialSerializer(envio, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class RegistrarCompraView(APIView):
    """POST /solicitudes/{id}/compra/ — registra la compra realizada (Yajaira/Erik).
    PATCH /solicitudes/{id}/compra/ — corrige la compra ya registrada (monto, proveedor, foto,
    notas, quién compró), mientras la solicitud siga 'en_compra' — es decir, antes de registrar
    el envío al rancho. Una vez enviada, el monto queda fijo."""

    permission_classes = [IsAuthenticated, PuedeRegistrarCompra]

    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        if solicitud.estado != SolicitudMaterial.Estado.AUTORIZADA:
            return Response(
                {'detail': 'Solo se puede registrar la compra de solicitudes autorizadas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if hasattr(solicitud, 'compra'):
            return Response(
                {'detail': 'Esta solicitud ya tiene una compra registrada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CompraSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        compra = serializer.save(solicitud=solicitud, registrado_por=request.user)

        solicitud.estado = SolicitudMaterial.Estado.EN_COMPRA
        solicitud.save(update_fields=['estado', 'updated_at'])

        return Response(CompraSerializer(compra).data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        if not hasattr(solicitud, 'compra'):
            return Response(
                {'detail': 'Esta solicitud todavía no tiene una compra registrada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if solicitud.estado != SolicitudMaterial.Estado.EN_COMPRA:
            return Response(
                {'detail': 'Solo se puede corregir la compra mientras la solicitud está en compra, antes de registrar el envío.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CompraSerializer(solicitud.compra, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        compra = serializer.save()

        return Response(CompraSerializer(compra).data)


class RecepcionesSolicitudView(APIView):
    """GET/POST /solicitudes/{id}/recepciones/ — checklist de recepción de campo/inventario."""

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeRegistrarRecepcion()]
        return [IsAuthenticated()]

    def get(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        recepciones = RecepcionMaterial.objects.filter(envio__solicitud=solicitud).select_related(
            'recibido_por', 'envio'
        ).prefetch_related('items')
        return Response(RecepcionMaterialSerializer(recepciones, many=True, context={'request': request}).data)

    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial.objects.prefetch_related('items'), pk=pk)

        envio_id = request.data.get('envio')
        if envio_id:
            envio = get_object_or_404(EnvioMaterial, pk=envio_id, solicitud=solicitud)
        else:
            envio = solicitud.envios.order_by('-created_at').first()
        if not envio:
            return Response(
                {'envio': 'Esta solicitud todavía no tiene ningún envío registrado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if envio.enviado_por_id == request.user.id:
            return Response(
                {'recibido_por': 'Quien recibe el material debe ser distinto de quien lo envió.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estado_general = request.data.get('estado_general')
        if estado_general not in RecepcionMaterial.EstadoGeneral.values:
            return Response({'estado_general': 'Estado general inválido.'}, status=status.HTTP_400_BAD_REQUEST)

        en_yarda_raw = request.data.get('en_yarda')
        en_yarda = None if en_yarda_raw is None else str(en_yarda_raw).strip().lower() in ('true', '1')

        items, error = _parse_items_json(request.data.get('items'))
        if error:
            return Response({'items': error}, status=status.HTTP_400_BAD_REQUEST)

        audio = request.FILES.get('audio')
        if audio:
            error_audio = _validar_audio(audio)
            if error_audio:
                return Response({'audio': error_audio}, status=status.HTTP_400_BAD_REQUEST)

        items_por_id = {item.id: item for item in solicitud.items.all()}
        preparados = []
        for item_data in items:
            try:
                item_id = int(item_data.get('item_solicitud'))
                item_solicitud = items_por_id[item_id]
                cantidad = _to_decimal(item_data.get('cantidad_recibida'), 'cantidad_recibida')
                estado_item = item_data.get('estado_item')
            except (TypeError, ValueError, KeyError):
                return Response(
                    {'items': 'Cada ítem debe referenciar un "item_solicitud" válido y una "cantidad_recibida" numérica mayor a cero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if estado_item not in ItemRecepcion.EstadoItem.values:
                return Response({'items': f'Estado de ítem inválido: {estado_item}.'}, status=status.HTTP_400_BAD_REQUEST)
            foto = request.FILES.get(f'foto_item_{item_id}')
            preparados.append({
                'item_solicitud': item_solicitud,
                'cantidad_recibida': cantidad,
                'estado_item': estado_item,
                'notas': item_data.get('notas', ''),
                'foto': foto,
            })

        recepcion = RecepcionMaterial(
            envio=envio,
            recibido_por=request.user,
            estado_general=estado_general,
            en_yarda=en_yarda,
            notas=request.data.get('notas', ''),
            audio=audio,
        )
        recepcion.full_clean()
        recepcion.save()

        for datos in preparados:
            ItemRecepcion.objects.create(recepcion=recepcion, **datos)
            item_solicitud = datos['item_solicitud']
            item_solicitud.cantidad_recibida = item_solicitud.cantidad_recibida + datos['cantidad_recibida']
            item_solicitud.save(update_fields=['cantidad_recibida'])

        fotos_llegada = request.FILES.getlist('fotos_llegada')
        for foto in fotos_llegada[:4]:
            FotoEnvio.objects.create(envio=envio, foto=foto, momento=FotoEnvio.Momento.LLEGADA, uploaded_by=request.user)

        items_enviados = [item for item in solicitud.items.all() if item.cantidad_enviada > 0]
        if items_enviados:
            todos_completos = all(item.cantidad_recibida >= item.cantidad_enviada for item in items_enviados)
            algo_recibido = any(item.cantidad_recibida > 0 for item in items_enviados)
            envio.estado = EnvioMaterial.Estado.ENTREGADO if todos_completos else EnvioMaterial.Estado.ENTREGADO_PARCIAL
            envio.save(update_fields=['estado'])

            if todos_completos:
                solicitud.estado = SolicitudMaterial.Estado.RECIBIDA_COMPLETA
            elif algo_recibido:
                solicitud.estado = SolicitudMaterial.Estado.RECIBIDA_PARCIAL
            solicitud.save(update_fields=['estado', 'updated_at'])

        return Response(
            RecepcionMaterialSerializer(recepcion, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class DarEntradaRecepcionView(APIView):
    """POST /solicitudes/{id}/recepciones/{recepcion_id}/dar-entrada/ — Yajaira revisa lo que
    reportó Campo (fotos, audio, cantidades) contra la compra y confirma: aquí (y no en la
    recepción de Campo) es donde se genera el MovimientoInventario real y sube el stock.

    Body opcional:
    - {'ubicaciones': {'<item_recepcion_id>': <ubicacion_id>, ...}} — ubicación de los productos
      NUEVOS que se dan de alta. Los productos que ya existen conservan siempre su ubicación
      (no hay traslados entre ubicaciones).
    - {'productos_nuevos': {'<item_recepcion_id>': {'codigo': ..., 'categoria': <id>,
      'unidad_medida': ..., 'stock_minimo': ..., 'costo_unitario': ..., 'criticidad': ...}, ...}}
      — da de alta en catálogo (código + QR) los ítems que se solicitaron como "producto nuevo"
      (sin producto de catálogo ligado). 'ubicacion' para estos sale de 'ubicaciones' con el mismo
      item_recepcion_id. Si falta algún dato obligatorio para un ítem nuevo, no se aplica nada
      (ni para ese ítem ni para el resto) y se regresa 400 detallando qué falta — antes estos
      ítems se saltaban en silencio y el material llegaba sin subir al stock."""

    permission_classes = [IsAuthenticated, PuedeDarEntradaRecepcion]

    def post(self, request, pk, recepcion_id):
        solicitud = get_object_or_404(SolicitudMaterial, pk=pk)
        recepcion = get_object_or_404(
            RecepcionMaterial.objects.prefetch_related('items__item_solicitud__producto'),
            pk=recepcion_id, envio__solicitud=solicitud,
        )
        if recepcion.entrada_confirmada:
            return Response(
                {'detail': 'Ya se le dio entrada a esta recepción.'}, status=status.HTTP_400_BAD_REQUEST,
            )

        ubicaciones_elegidas = request.data.get('ubicaciones') or {}
        productos_nuevos = request.data.get('productos_nuevos') or {}

        items_a_procesar = [
            item_recepcion for item_recepcion in recepcion.items.all()
            if item_recepcion.cantidad_recibida > 0
        ]

        # Primera pasada: valida que todo ítem sin producto de catálogo traiga los datos
        # necesarios para darlo de alta, antes de tocar stock de ningún ítem.
        errores = []
        for item_recepcion in items_a_procesar:
            if item_recepcion.item_solicitud.producto:
                continue
            datos = productos_nuevos.get(str(item_recepcion.id)) or {}
            ubicacion_id = ubicaciones_elegidas.get(str(item_recepcion.id)) or datos.get('ubicacion')
            faltantes = [
                campo for campo, valor in (('codigo', datos.get('codigo')), ('categoria', datos.get('categoria')))
                if not valor
            ]
            if not ubicacion_id:
                faltantes.append('ubicacion')
            if faltantes:
                errores.append({
                    'item_recepcion': item_recepcion.id,
                    'descripcion': item_recepcion.item_solicitud.descripcion_libre,
                    'faltan': faltantes,
                })
            elif not Ubicacion.objects.filter(pk=ubicacion_id).first() or not Ubicacion.objects.get(
                pk=ubicacion_id,
            ).codigo_valido(datos['codigo']):
                errores.append({
                    'item_recepcion': item_recepcion.id,
                    'descripcion': item_recepcion.item_solicitud.descripcion_libre,
                    'faltan': [],
                    'detail': f"El código {datos['codigo']} no corresponde a la serie de la ubicación elegida.",
                })
            elif Producto.objects.filter(codigo=datos['codigo']).exists():
                errores.append({
                    'item_recepcion': item_recepcion.id,
                    'descripcion': item_recepcion.item_solicitud.descripcion_libre,
                    'faltan': [],
                    'detail': f"Ya existe un producto con el código {datos['codigo']}.",
                })

        if errores:
            return Response(
                {
                    'detail': 'Faltan datos para dar de alta uno o más productos nuevos.',
                    'productos_nuevos_pendientes': errores,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            for item_recepcion in items_a_procesar:
                item_solicitud = item_recepcion.item_solicitud
                producto = item_solicitud.producto
                ubicacion_id = ubicaciones_elegidas.get(str(item_recepcion.id))

                if not producto:
                    datos = productos_nuevos[str(item_recepcion.id)]
                    ubicacion_nueva = get_object_or_404(
                        Ubicacion, pk=ubicacion_id or datos.get('ubicacion'),
                    )
                    categoria = get_object_or_404(CategoriaInventario, pk=datos['categoria'])
                    producto = Producto.objects.create(
                        codigo=datos['codigo'],
                        descripcion=item_solicitud.descripcion_libre,
                        categoria=categoria,
                        ubicacion=ubicacion_nueva,
                        unidad_medida=datos.get('unidad_medida') or Producto.UnidadMedida.PIEZA,
                        stock_minimo=datos.get('stock_minimo') or 0,
                        costo_unitario=datos.get('costo_unitario') or 0,
                        criticidad=datos.get('criticidad') or Producto.Criticidad.MEDIA,
                    )
                    item_solicitud.producto = producto
                    item_solicitud.save(update_fields=['producto'])

                stock_anterior = producto.stock_actual
                stock_resultante = stock_anterior + item_recepcion.cantidad_recibida
                producto.stock_actual = stock_resultante
                producto.save(update_fields=['stock_actual', 'updated_at'])

                MovimientoInventario.objects.create(
                    producto=producto,
                    tipo=MovimientoInventario.Tipo.ENTRADA,
                    cantidad=item_recepcion.cantidad_recibida,
                    stock_anterior=stock_anterior,
                    stock_resultante=stock_resultante,
                    responsable=request.user,
                    solicitud=solicitud,
                    uso_descripcion=f'Entrada confirmada por recepción de la solicitud {solicitud.folio}',
                    fecha_movimiento=timezone.localdate(),
                    validado=True,
                    validado_por=request.user,
                )

            recepcion.entrada_confirmada = True
            recepcion.entrada_confirmada_por = request.user
            recepcion.entrada_confirmada_en = timezone.now()
            recepcion.save(
                update_fields=['entrada_confirmada', 'entrada_confirmada_por', 'entrada_confirmada_en'],
            )

        return Response(RecepcionMaterialSerializer(recepcion, context={'request': request}).data)


class EntradaRapidaView(APIView):
    """POST /movimientos/entrada-rapida/ — alta rápida de material que Yajaira ya tiene
    físicamente en la mano, sin pasar por Adquisiciones (sin solicitud, sin factura, sin
    proveedor). A diferencia de DarEntradaRecepcionView, aquí ella elige la ubicación antes
    de elegir el material y la cantidad."""

    permission_classes = [IsAuthenticated, PuedeDarEntradaRecepcion]

    def post(self, request):
        producto = get_object_or_404(Producto, pk=request.data.get('producto'))

        try:
            cantidad = Decimal(str(request.data.get('cantidad', '')))
        except InvalidOperation:
            return Response({'cantidad': 'Cantidad inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        if cantidad <= 0:
            return Response({'cantidad': 'La cantidad debe ser mayor a 0.'}, status=status.HTTP_400_BAD_REQUEST)

        stock_anterior = producto.stock_actual
        stock_resultante = stock_anterior + cantidad
        producto.stock_actual = stock_resultante
        producto.save(update_fields=['stock_actual', 'updated_at'])

        movimiento = MovimientoInventario.objects.create(
            producto=producto,
            tipo=MovimientoInventario.Tipo.ENTRADA,
            cantidad=cantidad,
            stock_anterior=stock_anterior,
            stock_resultante=stock_resultante,
            responsable=request.user,
            uso_descripcion=request.data.get('notas') or 'Entrada rápida (sin factura/proveedor)',
            fecha_movimiento=timezone.localdate(),
            validado=True,
            validado_por=request.user,
        )
        return Response(
            MovimientoInventarioSerializer(movimiento, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class ComparativoSolicitudView(APIView):
    """GET /solicitudes/{id}/comparativo/ — solicitado vs enviado vs recibido, por ítem."""

    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]

    def get(self, request, pk):
        solicitud = get_object_or_404(SolicitudMaterial.objects.prefetch_related('items__producto'), pk=pk)
        comparativo = []
        for item in solicitud.items.all():
            diferencia = item.cantidad_recibida - item.cantidad_enviada
            comparativo.append({
                'item_solicitud': item.id,
                'nombre': item.producto.descripcion if item.producto else item.descripcion_libre,
                'unidad': item.unidad or (item.producto.get_unidad_medida_display() if item.producto else ''),
                'cantidad_solicitada': item.cantidad_solicitada,
                'cantidad_enviada': item.cantidad_enviada,
                'cantidad_recibida': item.cantidad_recibida,
                'diferencia': diferencia,
            })
        return Response({'folio': solicitud.folio, 'items': comparativo})


class RelacionComprasListCreateView(generics.ListCreateAPIView):
    """GET: historial de relaciones (Yajaira, Minerva, Superadmin). POST: genera una relación en borrador
    con las compras sin asignar dentro del rango de fechas dado (Yajaira/Superadmin)."""

    serializer_class = RelacionComprasSerializer
    queryset = RelacionCompras.objects.select_related('generado_por').prefetch_related(
        'compras__solicitud', 'compras__movimiento__producto', 'compras__comprado_por', 'compras__registrado_por',
    )

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeGestionarRelacionCompras()]
        return [IsAuthenticated(), PuedeVerReportesCompletos()]

    def create(self, request, *args, **kwargs):
        fecha_inicio = request.data.get('fecha_inicio')
        fecha_fin = request.data.get('fecha_fin')
        if not fecha_inicio or not fecha_fin:
            return Response(
                {'detail': 'Debes indicar fecha_inicio y fecha_fin.'}, status=status.HTTP_400_BAD_REQUEST,
            )

        compras = Compra.objects.filter(
            fecha_compra__gte=fecha_inicio, fecha_compra__lte=fecha_fin, relaciones__isnull=True,
        )
        if not compras.exists():
            return Response(
                {'detail': 'No hay compras sin asignar en ese rango de fechas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        relacion = RelacionCompras.objects.create(
            fecha_inicio=fecha_inicio, fecha_fin=fecha_fin, generado_por=request.user,
        )
        relacion.compras.set(compras)

        return Response(RelacionComprasSerializer(relacion).data, status=status.HTTP_201_CREATED)


class RelacionComprasDetailView(generics.RetrieveAPIView):
    queryset = RelacionCompras.objects.select_related('generado_por').prefetch_related(
        'compras__solicitud', 'compras__movimiento__producto', 'compras__comprado_por', 'compras__registrado_por',
    )
    serializer_class = RelacionComprasSerializer
    permission_classes = [IsAuthenticated, PuedeVerReportesCompletos]


class EnviarRelacionComprasView(APIView):
    """POST /relaciones-compras/{id}/enviar/ — Yajaira marca la relación como enviada y el
    sistema da de alta automáticamente una Factura en Facturación por cada compra incluida,
    para que Minerva les dé seguimiento ahí sin tener que entrar a Inventario."""

    permission_classes = [IsAuthenticated, PuedeGestionarRelacionCompras]

    def post(self, request, pk):
        relacion = get_object_or_404(RelacionCompras, pk=pk)
        if relacion.estado != RelacionCompras.Estado.BORRADOR:
            return Response(
                {'detail': 'Esta relación ya fue enviada.'}, status=status.HTTP_400_BAD_REQUEST,
            )
        relacion.estado = RelacionCompras.Estado.ENVIADA
        relacion.enviada_en = timezone.now()
        relacion.save(update_fields=['estado', 'enviada_en'])

        for compra in relacion.compras.all():
            crear_factura_desde_compra(compra, request.user)

        return Response(RelacionComprasSerializer(relacion).data)


class ReporteFaltanteListCreateView(generics.ListCreateAPIView):
    serializer_class = ReporteFaltanteDanioSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), PuedeReportarFaltante()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = ReporteFaltanteDanio.objects.select_related('producto', 'reportado_por', 'ubicacion', 'resuelto_por')
        p = self.request.query_params

        estado = p.get('estado')
        tipo = p.get('tipo')
        if estado:
            qs = qs.filter(estado=estado)
        if tipo:
            qs = qs.filter(tipo=tipo)

        return qs


class ResolverReporteView(APIView):
    permission_classes = [IsAuthenticated, PuedeResolverReporte]

    def patch(self, request, pk):
        reporte = get_object_or_404(ReporteFaltanteDanio, pk=pk)
        serializer = ResolverReporteSerializer(reporte, data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ReporteFaltanteDanioSerializer(reporte).data)
