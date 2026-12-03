from django.contrib import admin

from .models import (
    AdvertenciaChecklist,
    AlertaFlota,
    AudioChecklist,
    CambioAceite,
    ChecklistVehiculo,
    FotoChecklist,
    FotoMantenimiento,
    MantenimientoTraila,
    MovimientoVehiculo,
    Vehiculo,
)


@admin.register(Vehiculo)
class VehiculoAdmin(admin.ModelAdmin):
    list_display = ('equipo', 'nombre', 'tipo', 'marca', 'modelo', 'anio', 'estado', 'kilometraje_actual')
    list_filter = ('tipo', 'estado')
    search_fields = ('equipo', 'nombre', 'marca', 'modelo', 'placas', 'numero_serie')


class FotoChecklistInline(admin.TabularInline):
    model = FotoChecklist
    extra = 0


class AudioChecklistInline(admin.TabularInline):
    model = AudioChecklist
    extra = 0
    raw_id_fields = ('uploaded_by',)


class AdvertenciaChecklistInline(admin.TabularInline):
    model = AdvertenciaChecklist
    extra = 0
    raw_id_fields = ('creada_por',)


@admin.register(ChecklistVehiculo)
class ChecklistVehiculoAdmin(admin.ModelAdmin):
    list_display = ('vehiculo', 'tipo_reporte', 'responsable', 'fecha_hora', 'km_reporte', 'validado')
    list_filter = ('tipo_reporte', 'validado', 'vehiculo')
    search_fields = ('vehiculo__nombre', 'responsable__username')
    raw_id_fields = ('vehiculo', 'responsable', 'validado_por', 'traila')
    inlines = [FotoChecklistInline, AudioChecklistInline, AdvertenciaChecklistInline]


@admin.register(AlertaFlota)
class AlertaFlotaAdmin(admin.ModelAdmin):
    list_display = ('vehiculo', 'tipo', 'activa', 'resuelta', 'fecha_alerta', 'km_alerta')
    list_filter = ('tipo', 'activa', 'resuelta')
    search_fields = ('vehiculo__nombre',)
    raw_id_fields = ('vehiculo', 'resuelta_por')


@admin.register(CambioAceite)
class CambioAceiteAdmin(admin.ModelAdmin):
    list_display = ('vehiculo', 'fecha', 'estado', 'km_horas', 'registrado_por')
    list_filter = ('estado', 'vehiculo')
    search_fields = ('vehiculo__nombre',)
    raw_id_fields = ('vehiculo', 'registrado_por')


class FotoMantenimientoInline(admin.TabularInline):
    model = FotoMantenimiento
    extra = 0
    raw_id_fields = ('uploaded_by',)


@admin.register(MantenimientoTraila)
class MantenimientoTrailaAdmin(admin.ModelAdmin):
    list_display = ('vehiculo', 'responsable', 'fecha_hora')
    list_filter = ('vehiculo',)
    raw_id_fields = ('vehiculo', 'responsable')
    inlines = [FotoMantenimientoInline]


@admin.register(MovimientoVehiculo)
class MovimientoVehiculoAdmin(admin.ModelAdmin):
    list_display = ('vehiculo', 'fecha', 'concepto', 'solicitado_por', 'requirio_compra', 'registrado_por')
    list_filter = ('requirio_compra', 'vehiculo')
    search_fields = ('vehiculo__nombre', 'concepto', 'solicitado_por')
    raw_id_fields = ('vehiculo', 'registrado_por')
