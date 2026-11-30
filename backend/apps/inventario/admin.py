from django.contrib import admin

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


@admin.register(CategoriaInventario)
class CategoriaInventarioAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'color', 'icono')
    search_fields = ('nombre',)


@admin.register(Ubicacion)
class UbicacionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'descripcion')


@admin.register(PersonaReserva)
class PersonaReservaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activo')
    list_editable = ('activo',)
    search_fields = ('nombre',)


@admin.register(GrupoMaterial)
class GrupoMaterialAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'ubicacion', 'cantidad_productos', 'creado_por', 'created_at')
    list_filter = ('ubicacion',)
    search_fields = ('nombre',)
    raw_id_fields = ('creado_por',)

    def cantidad_productos(self, obj):
        return obj.productos.count()
    cantidad_productos.short_description = 'Materiales'


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = (
        'codigo', 'descripcion', 'categoria', 'ubicacion', 'grupo', 'stock_actual', 'stock_minimo',
        'costo_unitario', 'criticidad', 'clase_abc', 'activo',
    )
    list_filter = ('categoria', 'ubicacion', 'activo', 'criticidad', 'clase_abc')
    search_fields = ('codigo', 'descripcion')


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = (
        'producto', 'tipo', 'cantidad', 'responsable', 'fecha_movimiento', 'validado', 'rechazado',
        'en_resguardo', 'resguardo_cerrado',
    )
    list_filter = ('tipo', 'validado', 'rechazado', 'en_resguardo', 'resguardo_cerrado')
    search_fields = ('producto__codigo', 'producto__descripcion', 'responsable__username')
    raw_id_fields = ('producto', 'responsable', 'validado_por', 'solicitud', 'resguardo_cerrado_por')


class ItemSolicitudInline(admin.TabularInline):
    model = ItemSolicitud
    extra = 0


@admin.register(SolicitudMaterial)
class SolicitudMaterialAdmin(admin.ModelAdmin):
    list_display = ('folio', 'area', 'solicitante', 'estado', 'created_at')
    list_filter = ('estado', 'area')
    search_fields = ('folio', 'descripcion_necesidad', 'solicitante__username')
    raw_id_fields = ('solicitante', 'autorizado_por', 'created_by')
    inlines = [ItemSolicitudInline]


class FotoEnvioInline(admin.TabularInline):
    model = FotoEnvio
    extra = 0


@admin.register(EnvioMaterial)
class EnvioMaterialAdmin(admin.ModelAdmin):
    list_display = ('solicitud', 'enviado_por', 'fecha_envio', 'estado')
    list_filter = ('estado',)
    raw_id_fields = ('solicitud', 'enviado_por')
    inlines = [FotoEnvioInline]


class ItemRecepcionInline(admin.TabularInline):
    model = ItemRecepcion
    extra = 0


@admin.register(RecepcionMaterial)
class RecepcionMaterialAdmin(admin.ModelAdmin):
    list_display = ('envio', 'recibido_por', 'fecha_recepcion', 'estado_general', 'entrada_confirmada')
    list_filter = ('estado_general', 'entrada_confirmada')
    raw_id_fields = ('envio', 'recibido_por', 'entrada_confirmada_por')
    inlines = [ItemRecepcionInline]


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'proveedor', 'comprado_por', 'registrado_por', 'monto_total', 'fecha_compra')
    list_filter = ('fecha_compra',)
    search_fields = ('proveedor',)
    raw_id_fields = ('solicitud', 'movimiento', 'proveedor_ref', 'comprado_por', 'registrado_por')


@admin.register(RelacionCompras)
class RelacionComprasAdmin(admin.ModelAdmin):
    list_display = ('folio', 'fecha_inicio', 'fecha_fin', 'estado', 'generado_por', 'created_at')
    list_filter = ('estado',)
    raw_id_fields = ('generado_por',)
    filter_horizontal = ('compras',)


@admin.register(ReporteFaltanteDanio)
class ReporteFaltanteDanioAdmin(admin.ModelAdmin):
    list_display = ('tipo', 'producto', 'reportado_por', 'estado', 'created_at')
    list_filter = ('tipo', 'estado')
    search_fields = ('descripcion', 'producto__codigo')
    raw_id_fields = ('producto', 'reportado_por', 'ubicacion', 'resuelto_por')
