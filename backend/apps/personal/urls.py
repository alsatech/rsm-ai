from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AbonoViewSet, CapacitacionViewSet, DocumentoViewSet, EmpleadoViewSet, EquipoViewSet, ExportarPlantillaView,
    FamiliarViewSet, IncidenciaViewSet, PrestamoViewSet, RayaLineaViewSet, RayaViewSet, ResumenRHView,
    VacacionesViewSet,
)

router = DefaultRouter()
router.register('empleados', EmpleadoViewSet, basename='empleado')
router.register('familiares', FamiliarViewSet, basename='familiar')
router.register('documentos', DocumentoViewSet, basename='documento-empleado')
router.register('incidencias', IncidenciaViewSet, basename='incidencia')
router.register('capacitaciones', CapacitacionViewSet, basename='capacitacion')
router.register('equipo', EquipoViewSet, basename='equipo-entregado')
router.register('prestamos', PrestamoViewSet, basename='prestamo')
router.register('vacaciones', VacacionesViewSet, basename='vacaciones')
router.register('rayas', RayaViewSet, basename='raya')
router.register('raya-lineas', RayaLineaViewSet, basename='raya-linea')
router.register('abonos', AbonoViewSet, basename='abono')

urlpatterns = [
    path('resumen/', ResumenRHView.as_view(), name='rh-resumen'),
    path('exportar/', ExportarPlantillaView.as_view(), name='rh-exportar'),
    path('', include(router.urls)),
]
