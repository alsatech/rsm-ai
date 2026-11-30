import api from './axios'

export const getProductos = (params) => api.get('/api/v1/inventario/productos/', { params })
export const getProducto = (id) => api.get(`/api/v1/inventario/productos/${id}/`)
export const createProducto = (data) => api.post('/api/v1/inventario/productos/', data)
export const updateProducto = (id, data) => api.patch(`/api/v1/inventario/productos/${id}/`, data)
export const deleteProducto = (id) => api.delete(`/api/v1/inventario/productos/${id}/`)
export const reactivarProducto = (id) => api.post(`/api/v1/inventario/productos/${id}/reactivar/`)
export const getSiguienteCodigoProducto = (ubicacion) => api.get('/api/v1/inventario/productos/siguiente-codigo/', { params: { ubicacion } })
export const ajustarStockProducto = (id, data) => api.post(`/api/v1/inventario/productos/${id}/ajustar-stock/`, data)
export const getGeneradoresInventario = () => api.get('/api/v1/inventario/generadores/')
export const getMovimientosProducto = (id) => api.get(`/api/v1/inventario/productos/${id}/movimientos/`)
export const recalcularClasificacionABC = () =>
  api.post('/api/v1/inventario/productos/clasificacion-abc/recalcular/')

export const getMovimientos = (params) => api.get('/api/v1/inventario/movimientos/', { params })
export const getMovimiento = (id) => api.get(`/api/v1/inventario/movimientos/${id}/`)
export const createMovimiento = (data) =>
  api.post('/api/v1/inventario/movimientos/', data, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const registrarEntradaRapida = (data) => api.post('/api/v1/inventario/movimientos/entrada-rapida/', data)
export const cancelarMovimiento = (id, data) => api.patch(`/api/v1/inventario/movimientos/${id}/cancelar/`, data)
export const cerrarResguardo = (id, data) =>
  api.patch(`/api/v1/inventario/movimientos/${id}/cerrar-resguardo/`, data)

export const getPersonal = () => api.get('/api/v1/inventario/personal/')
export const createPersona = (data) => api.post('/api/v1/inventario/personal/', data)

export const getCategorias = () => api.get('/api/v1/inventario/categorias/')
export const getUbicaciones = () => api.get('/api/v1/inventario/ubicaciones/')

export const getGruposMaterial = (params) => api.get('/api/v1/inventario/grupos-material/', { params })
export const getGrupoMaterial = (id) => api.get(`/api/v1/inventario/grupos-material/${id}/`)
export const createGrupoMaterial = (data) => api.post('/api/v1/inventario/grupos-material/', data)
export const updateGrupoMaterial = (id, data) => api.patch(`/api/v1/inventario/grupos-material/${id}/`, data)
export const deleteGrupoMaterial = (id) => api.delete(`/api/v1/inventario/grupos-material/${id}/`)
export const getAlertasStock = () => api.get('/api/v1/inventario/alertas-stock/')
export const getResumenInventario = () => api.get('/api/v1/inventario/resumen/')
export const getExistencias = (params) =>
  api.get('/api/v1/inventario/historial/existencias/', { params })
export const getHistorialPDF = (params) =>
  api.get('/api/v1/inventario/historial/pdf/', { params, responseType: 'blob' })
export const getListaCompras = (params) =>
  api.get('/api/v1/inventario/lista-compras/', { params, responseType: 'blob' })

export const getListaComprasFilas = (params) =>
  api.get('/api/v1/inventario/lista-compras/filas/', { params })

// Adquisiciones — Protocolo de Adquisición, Recepción y Envío de Material (RSM, junio 2026)
export const getSolicitudes = (params) => api.get('/api/v1/inventario/solicitudes/', { params })
export const getSolicitud = (id) => api.get(`/api/v1/inventario/solicitudes/${id}/`)
export const createSolicitud = (data) => api.post('/api/v1/inventario/solicitudes/', data)
export const updateSolicitud = (id, data) => api.patch(`/api/v1/inventario/solicitudes/${id}/`, data)
export const autorizarSolicitud = (id, data) =>
  api.post(`/api/v1/inventario/solicitudes/${id}/autorizar/`, data)
export const rechazarSolicitud = (id, data) =>
  api.post(`/api/v1/inventario/solicitudes/${id}/rechazar/`, data)
export const enviarSolicitud = (id, formData) =>
  api.post(`/api/v1/inventario/solicitudes/${id}/enviar/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const getRecepciones = (solicitudId) =>
  api.get(`/api/v1/inventario/solicitudes/${solicitudId}/recepciones/`)
export const crearRecepcion = (solicitudId, formData) =>
  api.post(`/api/v1/inventario/solicitudes/${solicitudId}/recepciones/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const darEntradaRecepcion = (solicitudId, recepcionId, ubicaciones = {}, productosNuevos = {}) =>
  api.post(`/api/v1/inventario/solicitudes/${solicitudId}/recepciones/${recepcionId}/dar-entrada/`, {
    ubicaciones,
    productos_nuevos: productosNuevos,
  })
export const getComparativoSolicitud = (id) => api.get(`/api/v1/inventario/solicitudes/${id}/comparativo/`)
export const registrarCompra = (solicitudId, formData) =>
  api.post(`/api/v1/inventario/solicitudes/${solicitudId}/compra/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const actualizarCompra = (solicitudId, formData) =>
  api.patch(`/api/v1/inventario/solicitudes/${solicitudId}/compra/`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const getUsuarios = () => api.get('/api/v1/auth/usuarios/')

export const getRelacionesCompras = (params) => api.get('/api/v1/inventario/relaciones-compras/', { params })
export const getRelacionCompras = (id) => api.get(`/api/v1/inventario/relaciones-compras/${id}/`)
export const crearRelacionCompras = (data) => api.post('/api/v1/inventario/relaciones-compras/', data)
export const enviarRelacionCompras = (id) => api.post(`/api/v1/inventario/relaciones-compras/${id}/enviar/`)

export const getReportesFaltantes = (params) =>
  api.get('/api/v1/inventario/reportes-faltantes/', { params })
export const createReporteFaltante = (formData) =>
  api.post('/api/v1/inventario/reportes-faltantes/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
export const resolverReporteFaltante = (id, data) =>
  api.patch(`/api/v1/inventario/reportes-faltantes/${id}/resolver/`, data)
