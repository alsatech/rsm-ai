import api from './axios'

const base = '/api/v1/personal'
const multipart = { headers: { 'Content-Type': 'multipart/form-data' } }

export const getResumenRH = () => api.get(`${base}/resumen/`)

export const getEmpleados = (params) => api.get(`${base}/empleados/`, { params })
export const getEmpleado = (id) => api.get(`${base}/empleados/${id}/`)
export const createEmpleado = (data) => api.post(`${base}/empleados/`, data)
export const updateEmpleado = (id, data) => api.patch(`${base}/empleados/${id}/`, data)
export const deleteEmpleado = (id) => api.delete(`${base}/empleados/${id}/`)
export const bajaEmpleado = (id, data) => api.post(`${base}/empleados/${id}/baja/`, data)
export const reactivarEmpleado = (id) => api.post(`${base}/empleados/${id}/reactivar/`)

// Recursos hijos (familiares, documentos, incidencias, capacitaciones, equipo)
export const listarRecurso = (recurso, params) => api.get(`${base}/${recurso}/`, { params })
export const crearRecurso = (recurso, data, conArchivo) =>
  api.post(`${base}/${recurso}/`, data, conArchivo ? multipart : undefined)
export const editarRecurso = (recurso, id, data, conArchivo) =>
  api.patch(`${base}/${recurso}/${id}/`, data, conArchivo ? multipart : undefined)
export const borrarRecurso = (recurso, id) => api.delete(`${base}/${recurso}/${id}/`)

export const getPrestamos = (params) => api.get(`${base}/prestamos/`, { params })
export const createPrestamo = (data) => api.post(`${base}/prestamos/`, data)
export const cancelarPrestamo = (id) => api.post(`${base}/prestamos/${id}/cancelar/`)
export const getDescuentosSemana = () => api.get(`${base}/prestamos/semana/`)
export const createAbono = (data) => api.post(`${base}/abonos/`, data)
export const deleteAbono = (id) => api.delete(`${base}/abonos/${id}/`)

// Los archivos de RH solo se descargan con el JWT: se bajan como blob y se abren.
export async function abrirArchivo(url) {
  const { data } = await api.get(url, { responseType: 'blob' })
  const objectUrl = URL.createObjectURL(data)
  const a = document.createElement('a')
  a.href = objectUrl
  a.target = '_blank'
  a.rel = 'noreferrer'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(objectUrl), 60000)
}

export async function descargarPlantillaExcel(estatus) {
  const { data } = await api.get(`${base}/exportar/`, { params: { estatus }, responseType: 'blob' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(data)
  a.download = `plantilla-rsm-${new Date().toISOString().slice(0, 10)}.xlsx`
  a.click()
  URL.revokeObjectURL(a.href)
}

export const mensajeError = (err, fallback) => {
  const d = err?.response?.data
  if (!d) return fallback
  if (typeof d === 'string') return fallback
  const v = d.detail ?? Object.values(d)[0]
  const msg = Array.isArray(v) ? v[0] : v
  return typeof msg === 'string' ? msg : fallback
}

// Vacaciones (solicitudes)
export const getSolicitudesVacaciones = (params) => api.get(`${base}/vacaciones/`, { params })
export const createSolicitudVacaciones = (data) => api.post(`${base}/vacaciones/`, data)
export const aprobarVacaciones = (id) => api.post(`${base}/vacaciones/${id}/aprobar/`)
export const rechazarVacaciones = (id, motivo_rechazo) => api.post(`${base}/vacaciones/${id}/rechazar/`, { motivo_rechazo })
export const cancelarVacaciones = (id) => api.post(`${base}/vacaciones/${id}/cancelar/`)
export const getCalendarioVacaciones = (params) => api.get(`${base}/vacaciones/calendario/`, { params })
export const getSaldosVacaciones = () => api.get(`${base}/vacaciones/saldos/`)

// Raya semanal
export const getRayas = () => api.get(`${base}/rayas/`)
export const getRaya = (id) => api.get(`${base}/rayas/${id}/`)
export const createRaya = (data) => api.post(`${base}/rayas/`, data)
export const deleteRaya = (id) => api.delete(`${base}/rayas/${id}/`)
export const pagarRaya = (id, fecha_pago) => api.post(`${base}/rayas/${id}/pagar/`, { fecha_pago })
export const reabrirRaya = (id) => api.post(`${base}/rayas/${id}/reabrir/`)
export const updateRayaLinea = (id, data) => api.patch(`${base}/raya-lineas/${id}/`, data)
export const createRayaLinea = (data) => api.post(`${base}/raya-lineas/`, data)
export const deleteRayaLinea = (id) => api.delete(`${base}/raya-lineas/${id}/`)
export async function descargarRayaExcel(id, nombre) {
  const { data } = await api.get(`${base}/rayas/${id}/exportar/`, { responseType: 'blob' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(data)
  a.download = `raya-${nombre}.xlsx`
  a.click()
  URL.revokeObjectURL(a.href)
}
