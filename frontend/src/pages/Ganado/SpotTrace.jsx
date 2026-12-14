import 'leaflet/dist/leaflet.css'

import L from 'leaflet'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CircleMarker, MapContainer, Marker, Polygon, Polyline, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'

import {
  crearSpotAsignacion,
  desactivarSpotAsignacion,
  getCorraletas,
  getRecorridos,
  getSpotAlertas,
  getSpotAsignaciones,
  getSpotEstado,
  getSpotPosiciones,
  resolverSpotAlerta,
} from '../../api/ganado'
import CapaCercas from '../../components/mapa/CapaCercas'
import { CERCAS_RANCHO } from '../../constants/cercasRancho'
import { useCercasVisibles } from '../../hooks/useCercasVisibles'
import { useToast } from '../../hooks/useToast'
import { distanciaALinea, distanciaMetros } from '../../utils/geo'

const CENTER = [29.515, -101.545]
const ZOOM = 12
const REFRESH_MS = 5 * 60 * 1000
const TICK_MS = 30 * 1000
const URL_PORTAL_SPOT = 'https://maps.findmespot.com/'
const COLOR_RASTRO = '#fa7268'

const RANGOS = [
  { id: 'vivo', label: 'En vivo' },
  { id: '1h', label: '1 h', horas: 1 },
  { id: '24h', label: '24 h', horas: 24 },
  { id: '7d', label: '7 días', horas: 24 * 7 },
  { id: '1m', label: '1 mes', horas: 24 * 30 },
]

const PERIMETRO_SANTA_MARGARITA = CERCAS_RANCHO.find((c) => c.nombre === 'SantaMargarita')?.coordenadas ?? []

const BATERIA_CONFIG = {
  GOOD: { label: 'Buena', icon: '🟢', bg: 'bg-accent', text: 'text-highlight', border: 'border-highlight' },
  LOW: { label: 'Baja', icon: '🟡', bg: 'bg-card', text: 'text-warning', border: 'border-warning' },
  CRITICAL: { label: 'Crítica', icon: '🔴', bg: 'bg-card', text: 'text-error', border: 'border-error' },
}

const TIPO_ALERTA_LABEL = {
  sin_senal: 'Sin señal',
  fuera_perimetro: 'Fuera del perímetro',
  bateria_baja: 'Batería baja',
  bateria_critica: 'Batería crítica',
}

function horaLocal(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function fechaHoraLocal(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function fechaCorta(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('es-MX', { day: '2-digit', month: 'short' })
}

function minutosDesde(iso, ahora) {
  if (!iso) return null
  return Math.max(0, Math.round((ahora.getTime() - new Date(iso).getTime()) / 60000))
}

function textoMinutos(minutos) {
  if (minutos === null) return 'sin datos'
  if (minutos < 1) return 'hace instantes'
  if (minutos < 60) return `hace ${minutos} min`
  const horas = Math.floor(minutos / 60)
  return `hace ${horas}h ${minutos % 60}min`
}

const iconoUltimaPosicion = L.divIcon({
  className: '',
  html: '<div class="spot-marker-pulse"></div><div class="spot-marker-dot"></div>',
  iconSize: [20, 20],
  iconAnchor: [10, 10],
})

// SPOT reporta lat/lng -99999 cuando el mensaje no trae fix GPS (p.ej. POWER-OFF).
// Esas coordenadas centinela rompen el fitBounds del mapa (fuerza el zoom al mínimo).
function tieneCoordenadaValida(p) {
  const lat = parseFloat(p.lat)
  const lng = parseFloat(p.lng)
  return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180
}

function aLatLng(p) {
  return [parseFloat(p.lat), parseFloat(p.lng)]
}

// Devuelve los filtros para pedir posiciones, o null si no hay nada que consultar.
function parametrosPosiciones(seleccion, asignacionActiva) {
  if (seleccion.tipo === 'asignacion') return { asignacion: seleccion.asignacionId }
  if (seleccion.tipo === 'fechas') return { desde: seleccion.desde, hasta: seleccion.hasta }
  if (seleccion.tipo === 'vivo') return asignacionActiva ? { asignacion: asignacionActiva.id } : null
  const { horas } = RANGOS.find((r) => r.id === seleccion.tipo)
  return { desde: new Date(Date.now() - horas * 60 * 60 * 1000).toISOString() }
}

// Acepta "29.515, -101.545" (coma, espacio o punto y coma). Devuelve [lat, lng] o null.
function parsearCoordenadas(texto) {
  const nums = (texto || '').replace(/[°;]/g, ' ').match(/-?\d+(?:\.\d+)?/g)
  if (!nums || nums.length !== 2) return null
  const [lat, lng] = nums.map(Number)
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return null
  return [lat, lng]
}

function VolarA({ destino }) {
  const map = useMap()
  useEffect(() => {
    if (destino) map.flyTo(destino.pos, Math.max(map.getZoom(), 16), { duration: 0.8 })
  }, [map, destino])
  return null
}

// Encuadra el mapa una sola vez por selección, para no mover la vista en cada actualización.
function AjustarVista({ clave, puntos }) {
  const map = useMap()
  const claveAjustada = useRef(null)
  useEffect(() => {
    if (!puntos.length || claveAjustada.current === clave) return
    claveAjustada.current = clave
    map.fitBounds(L.latLngBounds(puntos.map(aLatLng)), { padding: [40, 40], maxZoom: 15 })
  }, [map, clave, puntos])
  return null
}

function textoDistancia(metros) {
  return metros < 1000 ? `${Math.round(metros)} m` : `${(metros / 1000).toFixed(1)} km`
}

function masCercano(elementos, medir) {
  return elementos.reduce((mejor, elemento) => {
    const metros = medir(elemento)
    return !mejor || metros < mejor.metros ? { elemento, metros } : mejor
  }, null)
}

// El perímetro se excluye: la popup ya indica si está dentro o fuera.
const CERCAS_INTERNAS = CERCAS_RANCHO.filter((c) => c.nombre !== 'SantaMargarita')

function DetallePosicion({ posicion, corraletas }) {
  const punto = aLatLng(posicion)
  const corraleta = masCercano(corraletas, (c) => distanciaMetros(punto, aLatLng(c)))
  const cerca = masCercano(CERCAS_INTERNAS, (c) => distanciaALinea(punto, c.coordenadas))

  return (
    <Popup>
      <span style={{ fontFamily: 'DM Sans, sans-serif', fontSize: '12px' }}>
        {fechaHoraLocal(posicion.fecha_hora_spot)}<br />
        Batería: {BATERIA_CONFIG[posicion.bateria]?.label ?? posicion.bateria}<br />
        Tipo: {posicion.message_type}<br />
        {posicion.dentro_perimetro ? 'Dentro del perímetro' : '⚠️ Fuera del perímetro'}
        {corraleta && (
          <>
            <br />🐄 Corraleta más cercana: <b>{corraleta.elemento.nombre}</b> (a {textoDistancia(corraleta.metros)})
          </>
        )}
        {cerca && (
          <>
            <br />
            <span
              style={{ display: 'inline-block', width: 10, height: 10, marginRight: 4, borderRadius: 2, border: '1px solid #0a0f0d', background: cerca.elemento.color }}
            />
            Cerca más cercana: <b>{cerca.elemento.nombre}</b> (a {textoDistancia(cerca.metros)})
          </>
        )}
      </span>
    </Popup>
  )
}

function claseBoton(activo) {
  return `min-h-11 shrink-0 rounded-xl border-2 px-3 text-sm font-bold transition ${
    activo ? 'border-highlight bg-accent text-highlight' : 'border-border bg-card text-text-secondary hover:border-accent'
  }`
}

function descargarCSV(posiciones) {
  const filas = [
    ['hora', 'lat', 'lng', 'bateria', 'tipo_mensaje', 'dentro_perimetro'],
    ...posiciones.map((p) => [
      fechaHoraLocal(p.fecha_hora_spot),
      p.lat,
      p.lng,
      p.bateria,
      p.message_type,
      p.dentro_perimetro ? 'dentro' : 'fuera',
    ]),
  ]
  const csv = filas.map((fila) => fila.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `spot-trace-${new Date().toISOString().split('T')[0]}.csv`
  link.click()
  URL.revokeObjectURL(link.href)
}

export default function SpotTrace() {
  const { showToast } = useToast()
  const [cercasVisibles, toggleCercas] = useCercasVisibles()
  const [rastroVisible, setRastroVisible] = useState(true)
  const [corraletasVisibles, setCorraletasVisibles] = useState(true)

  const [seleccion, setSeleccion] = useState({ tipo: 'vivo' })
  const [panel, setPanel] = useState(null) // null · 'alertas' · 'recorridos' · 'fechas' · 'tabla' · 'coordenadas'
  const [fechas, setFechas] = useState({ desde: '', hasta: '' })
  const [textoCoordenadas, setTextoCoordenadas] = useState('')
  const [puntoManual, setPuntoManual] = useState(null) // { pos: [lat, lng] }
  const [estado, setEstado] = useState(null)
  const [alertas, setAlertas] = useState([])
  const [posiciones, setPosiciones] = useState([])
  const [corraletas, setCorraletas] = useState([])
  const [recorridosHoy, setRecorridosHoy] = useState([])
  const [historialAsignaciones, setHistorialAsignaciones] = useState([])

  const [cargando, setCargando] = useState(true)
  const [actualizando, setActualizando] = useState(false)
  const [ultimaActualizacion, setUltimaActualizacion] = useState(null)
  const [ahora, setAhora] = useState(new Date())

  const [formAsignacion, setFormAsignacion] = useState({ nombre: '', recorrido: '', notas: '' })
  const [guardandoAsignacion, setGuardandoAsignacion] = useState(false)

  // Descarta respuestas atrasadas si el usuario cambia de periodo antes de que lleguen.
  const consultaRef = useRef(0)

  const cargarDatos = useCallback(async () => {
    const consulta = ++consultaRef.current
    setActualizando(true)
    try {
      const [estadoResp, alertasResp] = await Promise.all([getSpotEstado(), getSpotAlertas()])
      const params = parametrosPosiciones(seleccion, estadoResp.data.asignacion_activa)
      const datos = params ? (await getSpotPosiciones(params)).data : []
      if (consulta !== consultaRef.current) return
      setEstado(estadoResp.data)
      setAlertas(alertasResp.data)
      setPosiciones(datos)
      setUltimaActualizacion(new Date())
    } catch {
      if (consulta === consultaRef.current) showToast('No se pudo actualizar el estado de SPOT Trace.', 'error')
    } finally {
      if (consulta === consultaRef.current) {
        setActualizando(false)
        setCargando(false)
      }
    }
  }, [seleccion, showToast])

  const cargarHistorial = useCallback(() => {
    getSpotAsignaciones().then(({ data }) => setHistorialAsignaciones(data)).catch(() => {})
  }, [])

  useEffect(() => {
    getCorraletas().then(({ data }) => setCorraletas(data)).catch(() => {})
    getRecorridos({ fecha: new Date().toLocaleDateString('en-CA') })
      .then(({ data }) => setRecorridosHoy(data))
      .catch(() => {})
    cargarHistorial()
  }, [cargarHistorial])

  useEffect(() => {
    cargarDatos()
    const interval = setInterval(cargarDatos, REFRESH_MS)
    return () => clearInterval(interval)
  }, [cargarDatos])

  useEffect(() => {
    const interval = setInterval(() => setAhora(new Date()), TICK_MS)
    return () => clearInterval(interval)
  }, [])

  const cambiarSeleccion = (nueva) => {
    setPosiciones([])
    setCargando(true)
    setSeleccion(nueva)
  }

  const alternarPanel = (nombre) => setPanel((actual) => (actual === nombre ? null : nombre))

  const handleMostrarFechas = (e) => {
    e.preventDefault()
    const desde = new Date(fechas.desde)
    const hasta = new Date(fechas.hasta)
    if (desde > hasta) {
      showToast('La fecha inicial debe ser anterior a la final.', 'alerta')
      return
    }
    hasta.setSeconds(59, 999)
    cambiarSeleccion({ tipo: 'fechas', desde: desde.toISOString(), hasta: hasta.toISOString() })
    setPanel(null)
  }

  const handleSeleccionarAsignacion = (a) => {
    cambiarSeleccion({ tipo: 'asignacion', asignacionId: a.id, nombre: a.nombre || 'Sin nombre' })
    setPanel(null)
  }

  const handleActivarAsignacion = async (e) => {
    e.preventDefault()
    if (!formAsignacion.nombre.trim()) {
      showToast('Ponle un nombre a la asignación para identificar la prueba.', 'alerta')
      return
    }
    setGuardandoAsignacion(true)
    try {
      await crearSpotAsignacion({
        nombre: formAsignacion.nombre.trim(),
        recorrido: formAsignacion.recorrido || null,
        notas: formAsignacion.notas,
      })
      setFormAsignacion({ nombre: '', recorrido: '', notas: '' })
      showToast('Rastreo SPOT activado.', 'exito')
      cargarDatos()
      cargarHistorial()
    } catch {
      showToast('No se pudo activar el rastreo.', 'error')
    } finally {
      setGuardandoAsignacion(false)
    }
  }

  const handleCerrarAsignacion = async () => {
    if (!estado?.asignacion_activa) return
    try {
      await desactivarSpotAsignacion(estado.asignacion_activa.id)
      showToast('Asignación cerrada.', 'exito')
      cargarDatos()
      cargarHistorial()
    } catch {
      showToast('No se pudo cerrar la asignación.', 'error')
    }
  }

  const handleResolverAlerta = async (id) => {
    try {
      await resolverSpotAlerta(id)
      setAlertas((prev) => prev.filter((a) => a.id !== id))
      showToast('Alerta resuelta.', 'exito')
    } catch {
      showToast('No se pudo resolver la alerta.', 'error')
    }
  }

  const opcionesRecorrido = useMemo(
    () =>
      recorridosHoy.map((r) => ({
        id: r.id,
        label: `${r.fecha} — ${r.responsable_detalle?.nombre || 'Recorrido'} (${r.estado_display})`,
      })),
    [recorridosHoy],
  )

  const ultima = estado?.ultima_posicion
  const minutosSinSenal = minutosDesde(ultima?.fecha_hora_spot, ahora)
  const bateriaInfo = ultima ? BATERIA_CONFIG[ultima.bateria] ?? BATERIA_CONFIG.GOOD : null
  const posicionesConFix = useMemo(() => posiciones.filter(tieneCoordenadaValida), [posiciones])
  // En vivo sin recorrido activo se muestra la última posición conocida del dispositivo.
  const puntos = useMemo(() => {
    if (posicionesConFix.length || cargando || seleccion.tipo !== 'vivo') return posicionesConFix
    return ultima && tieneCoordenadaValida(ultima) ? [ultima] : []
  }, [posicionesConFix, cargando, seleccion.tipo, ultima])
  const puntoFinal = puntos.length ? puntos[puntos.length - 1] : null
  const claveVista = JSON.stringify(seleccion)

  return (
    <div className="min-h-svh space-y-3 bg-bg px-2 py-3 sm:px-4">
      <style>{`
        .spot-marker-dot {
          position: absolute; inset: 4px; border-radius: 50%;
          background: #4ade80; border: 2px solid #0a0f0d;
        }
        .spot-marker-pulse {
          position: absolute; inset: -4px; border-radius: 50%;
          background: rgba(74, 222, 128, 0.4);
          animation: flotaPulse 1.6s ease-in-out infinite;
        }
        .spot-marker-alerta {
          display: flex; align-items: center; justify-content: center;
          width: 32px; height: 32px; font-size: 20px;
          filter: drop-shadow(0 0 4px rgba(248, 113, 113, 0.9));
        }
      `}</style>

      {/* Estado resumido del dispositivo */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-2xl border border-border bg-card px-4 py-2 text-sm">
        <span className="font-bold text-highlight">🛰️ RSM2026</span>
        <span className="text-text-secondary">
          Señal <span className="font-mono text-text">{textoMinutos(minutosSinSenal)}</span>
        </span>
        {bateriaInfo && (
          <span className={`font-bold ${bateriaInfo.text}`}>{bateriaInfo.icon} Batería {bateriaInfo.label.toLowerCase()}</span>
        )}
        {ultima && (
          <span className={`font-bold ${ultima.dentro_perimetro ? 'text-highlight' : 'text-error'}`}>
            {ultima.dentro_perimetro ? '✅ Dentro del perímetro' : '⚠️ FUERA del perímetro'}
          </span>
        )}
        {estado && !estado.asignacion_activa && (
          <span className="font-semibold text-warning">⏸️ Sin recorrido activo</span>
        )}
      </div>

      {/* Periodo */}
      <div className="flex gap-2 overflow-x-auto pb-1">
        {RANGOS.map((r) => (
          <button key={r.id} type="button" onClick={() => cambiarSeleccion({ tipo: r.id })} className={claseBoton(seleccion.tipo === r.id)}>
            {r.label}
          </button>
        ))}
        <button type="button" onClick={() => alternarPanel('fechas')} className={claseBoton(seleccion.tipo === 'fechas' || panel === 'fechas')}>
          📅 Fechas
        </button>
      </div>

      {/* Herramientas */}
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => alternarPanel('recorridos')} className={claseBoton(panel === 'recorridos' || seleccion.tipo === 'asignacion')}>
          🎯 Recorridos
        </button>
        <button type="button" onClick={() => alternarPanel('alertas')} className={claseBoton(panel === 'alertas')}>
          🔔 Alertas
          {alertas.length > 0 && (
            <span className="ml-2 rounded-full bg-error px-2 py-0.5 text-xs text-bg">{alertas.length}</span>
          )}
        </button>
        <button type="button" onClick={() => alternarPanel('tabla')} className={claseBoton(panel === 'tabla')}>
          📋 Tabla
        </button>
        <button type="button" onClick={() => alternarPanel('coordenadas')} className={claseBoton(panel === 'coordenadas' || !!puntoManual)}>
          📍 Coordenadas
        </button>
        <button type="button" onClick={cargarDatos} disabled={actualizando} className={`${claseBoton(false)} disabled:opacity-50`}>
          {actualizando ? 'Actualizando...' : '↻ Actualizar'}
        </button>
        <a href={URL_PORTAL_SPOT} target="_blank" rel="noreferrer" className={`${claseBoton(false)} flex items-center`}>
          Abrir en SPOT ↗
        </a>
      </div>

      {panel === 'fechas' && (
        <form onSubmit={handleMostrarFechas} className="grid gap-3 rounded-2xl border border-border bg-card p-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          {[['desde', 'Desde'], ['hasta', 'Hasta']].map(([campo, etiqueta]) => (
            <label key={campo} className="block text-sm font-medium text-text-secondary">
              {etiqueta}
              <input
                type="datetime-local"
                required
                value={fechas[campo]}
                onChange={(e) => setFechas((f) => ({ ...f, [campo]: e.target.value }))}
                className="mt-1 min-h-11 w-full rounded-lg border border-border bg-bg px-3 text-sm text-text outline-none focus:border-highlight"
              />
            </label>
          ))}
          <button type="submit" className="min-h-11 rounded-xl bg-accent px-6 text-sm font-bold text-highlight">
            Mostrar
          </button>
        </form>
      )}

      {panel === 'coordenadas' && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const pos = parsearCoordenadas(textoCoordenadas)
            if (!pos) {
              showToast('Coordenadas inválidas. Usa el formato: 29.515, -101.545', 'alerta')
              return
            }
            setPuntoManual({ pos })
          }}
          className="grid gap-3 rounded-2xl border border-border bg-card p-4 sm:grid-cols-[1fr_auto_auto] sm:items-end"
        >
          <label className="block text-sm font-medium text-text-secondary">
            Latitud, longitud
            <input
              type="text"
              inputMode="text"
              required
              placeholder="29.515, -101.545"
              value={textoCoordenadas}
              onChange={(e) => setTextoCoordenadas(e.target.value)}
              className="mt-1 min-h-11 w-full rounded-lg border border-border bg-bg px-3 text-sm text-text outline-none focus:border-highlight"
            />
          </label>
          <button type="submit" className="min-h-11 rounded-xl bg-accent px-6 text-sm font-bold text-highlight">
            Ver en mapa
          </button>
          {puntoManual && (
            <button
              type="button"
              onClick={() => { setPuntoManual(null); setTextoCoordenadas('') }}
              className="min-h-11 rounded-xl border border-border px-6 text-sm font-medium text-text-secondary"
            >
              Quitar
            </button>
          )}
        </form>
      )}

      {panel === 'alertas' && (
        <div className="rounded-2xl border border-border bg-card p-4">
            {alertas.length === 0 ? (
              <p className="text-sm text-text-secondary">✅ Sin alertas activas</p>
            ) : (
              <div className="space-y-2">
                {alertas.map((a) => (
                  <div key={a.id} className="rounded-xl border border-error/40 bg-bg p-3">
                    <p className="text-xs font-bold uppercase text-error">{TIPO_ALERTA_LABEL[a.tipo] ?? a.tipo}</p>
                    <p className="mt-1 text-sm text-text">{a.mensaje}</p>
                    <div className="mt-2 flex items-center justify-between">
                      <span className="text-xs text-text-secondary">{fechaHoraLocal(a.created_at)}</span>
                      <button
                        type="button"
                        onClick={() => handleResolverAlerta(a.id)}
                        className="rounded-lg border border-highlight px-2 py-1 text-xs font-bold text-highlight transition hover:bg-accent"
                      >
                        Resolver
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
        </div>
      )}

      {panel === 'recorridos' && (
        <div className="grid gap-4 rounded-2xl border border-border bg-card p-4 lg:grid-cols-2">
          <div>
            <p className="mb-3 text-sm font-bold uppercase tracking-wide text-text-secondary">Recorrido actual</p>
            {estado?.asignacion_activa ? (
              <div className="space-y-3 text-sm">
                <p className="font-bold text-highlight">{estado.asignacion_activa.nombre || 'Sin nombre'}</p>
                <p className="text-text">
                  {estado.asignacion_activa.recorrido_fecha
                    ? `Vinculada al recorrido del ${estado.asignacion_activa.recorrido_fecha}`
                    : 'Rastreo activo sin recorrido vinculado'}
                </p>
                {estado.asignacion_activa.notas && (
                  <p className="text-text-secondary">📝 {estado.asignacion_activa.notas}</p>
                )}
                <p className="text-xs text-text-secondary">
                  Iniciada: {fechaHoraLocal(estado.asignacion_activa.fecha_inicio)}
                </p>
                <button
                  type="button"
                  onClick={() => handleSeleccionarAsignacion(estado.asignacion_activa)}
                  className="w-full rounded-xl border-2 border-highlight py-2 text-sm font-bold text-highlight transition hover:bg-accent"
                >
                  🗺️ Ver este recorrido
                </button>
                <button
                  type="button"
                  onClick={handleCerrarAsignacion}
                  className="w-full rounded-xl border-2 border-error py-2 text-sm font-bold text-error transition hover:bg-error/10"
                >
                  Cerrar asignación
                </button>
              </div>
            ) : (
              <form onSubmit={handleActivarAsignacion} className="space-y-3">
                <div>
                  <label className="mb-1 block text-sm font-medium text-text-secondary">
                    Nombre de la prueba
                  </label>
                  <input
                    type="text"
                    value={formAsignacion.nombre}
                    onChange={(e) => setFormAsignacion((f) => ({ ...f, nombre: e.target.value }))}
                    required
                    placeholder="Ej. Prueba 3 — salida al patio"
                    className="w-full rounded-lg border border-border bg-bg px-3 py-2.5 text-sm text-text outline-none focus:border-highlight"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-sm font-medium text-text-secondary">
                    Recorrido (opcional)
                  </label>
                  <select
                    value={formAsignacion.recorrido}
                    onChange={(e) => setFormAsignacion((f) => ({ ...f, recorrido: e.target.value }))}
                    className="w-full rounded-lg border border-border bg-bg px-3 py-2.5 text-sm text-text outline-none focus:border-highlight"
                  >
                    <option value="">Sin vincular</option>
                    {opcionesRecorrido.map((o) => (
                      <option key={o.id} value={o.id}>{o.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-sm font-medium text-text-secondary">Notas</label>
                  <textarea
                    value={formAsignacion.notas}
                    onChange={(e) => setFormAsignacion((f) => ({ ...f, notas: e.target.value }))}
                    rows={2}
                    className="w-full rounded-lg border border-border bg-bg px-3 py-2.5 text-sm text-text outline-none focus:border-highlight"
                    placeholder="Opcional"
                  />
                </div>
                <button
                  type="submit"
                  disabled={guardandoAsignacion}
                  className="w-full rounded-xl bg-accent py-2.5 text-sm font-bold text-highlight transition hover:opacity-90 disabled:opacity-50"
                >
                  {guardandoAsignacion ? 'Activando...' : 'Activar rastreo'}
                </button>
              </form>
            )}

          </div>
          <div>
            <p className="mb-3 text-sm font-bold uppercase tracking-wide text-text-secondary">Historial de recorridos</p>
            {historialAsignaciones.filter((a) => !a.activa).length === 0 ? (
              <p className="text-sm text-text-secondary">Aún no hay recorridos cerrados.</p>
            ) : (
              <div className="max-h-72 space-y-2 overflow-y-auto">
                {historialAsignaciones.filter((a) => !a.activa).map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => handleSeleccionarAsignacion(a)}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                      seleccion.asignacionId === a.id ? 'border-highlight bg-highlight/10' : 'border-border bg-bg hover:border-accent'
                    }`}
                  >
                    <p className="font-semibold text-text">{a.nombre || 'Sin nombre'}</p>
                    <p className="mt-0.5 text-text-secondary">
                      {fechaHoraLocal(a.fecha_inicio)} — {a.fecha_fin ? fechaHoraLocal(a.fecha_fin) : 'en curso'}
                    </p>
                    {a.notas && <p className="mt-0.5 text-text-secondary">📝 {a.notas}</p>}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Mapa */}
      <div className="relative isolate overflow-hidden rounded-2xl border border-border" style={{ height: '70svh', minHeight: '420px' }}>
        <MapContainer center={CENTER} zoom={ZOOM} preferCanvas style={{ height: '100%', width: '100%' }}>
          <TileLayer
            attribution='Tiles &copy; <a href="https://www.esri.com">Esri</a>'
            url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
          />
          {/* Calles y nombres de lugares sobre el satélite */}
          <TileLayer url="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}" />
          <TileLayer url="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}" />

          <AjustarVista clave={claveVista} puntos={puntos} />
          <VolarA destino={puntoManual} />

          {puntoManual && (
            <CircleMarker
              center={puntoManual.pos}
              radius={9}
              pathOptions={{ color: '#ffffff', weight: 2, fillColor: '#06b6d4', fillOpacity: 1 }}
            >
              <Tooltip permanent direction="top" offset={[0, -8]} opacity={1}>
                <span style={{ fontFamily: 'DM Sans, sans-serif', fontSize: '12px', fontWeight: 700 }}>
                  Manual: {puntoManual.pos[0].toFixed(5)}, {puntoManual.pos[1].toFixed(5)}
                </span>
              </Tooltip>
            </CircleMarker>
          )}

          {PERIMETRO_SANTA_MARGARITA.length > 0 && (
            <Polygon positions={PERIMETRO_SANTA_MARGARITA} pathOptions={{ color: '#FFA500', weight: 4, fillOpacity: 0 }} />
          )}

          {cercasVisibles && <CapaCercas />}

          {corraletasVisibles && corraletas.map((c) => (
            <CircleMarker
              key={c.id}
              center={aLatLng(c)}
              radius={4}
              pathOptions={{ color: '#0a0f0d', fillColor: '#ffffff', fillOpacity: 0.9, weight: 1 }}
            >
              <Tooltip direction="top" offset={[0, -4]} opacity={0.95}>
                <span style={{ fontFamily: 'DM Sans, sans-serif', fontSize: '12px' }}>{c.nombre}</span>
              </Tooltip>
            </CircleMarker>
          ))}

          {rastroVisible && puntos.length > 1 && (
            <Polyline positions={puntos.map(aLatLng)} pathOptions={{ color: COLOR_RASTRO, weight: 3, opacity: 0.9 }} />
          )}

          {rastroVisible && puntos.slice(0, -1).map((p) => (
            <CircleMarker
              key={p.id}
              center={aLatLng(p)}
              radius={6}
              pathOptions={{
                color: '#ffffff',
                weight: 1.5,
                fillColor: p.message_type === 'TRACK' ? '#16a34a' : '#6b7280',
                fillOpacity: 1,
              }}
            >
              <DetallePosicion posicion={p} corraletas={corraletas} />
            </CircleMarker>
          ))}

          {puntoFinal && (
            <Marker position={aLatLng(puntoFinal)} icon={iconoUltimaPosicion}>
              <Tooltip permanent direction="bottom" offset={[0, 10]} opacity={1}>
                <span style={{ fontFamily: 'DM Sans, sans-serif', fontSize: '12px', fontWeight: 700 }}>RSM2026</span>
              </Tooltip>
              <DetallePosicion posicion={puntoFinal} corraletas={corraletas} />
            </Marker>
          )}
        </MapContainer>

        {/* Capas */}
        <div className="absolute right-2 top-2 z-[1000] flex flex-col items-end gap-1.5">
          {[
            ['🛰️ Rastro', rastroVisible, () => setRastroVisible((v) => !v)],
            ['🔲 Cercas', cercasVisibles, toggleCercas],
            ['🐄 Corraletas', corraletasVisibles, () => setCorraletasVisibles((v) => !v)],
          ].map(([etiqueta, activo, alternar]) => (
            <button
              key={etiqueta}
              type="button"
              onClick={alternar}
              className={`rounded-lg border-2 px-3 py-2 text-xs font-bold backdrop-blur-sm transition ${
                activo ? 'border-highlight bg-bg/90 text-highlight' : 'border-border bg-bg/70 text-text-secondary'
              }`}
            >
              {etiqueta}
            </button>
          ))}
        </div>

        {/* Resumen de lo que se está viendo */}
        <div className="absolute bottom-5 left-2 z-[1000] max-w-[85%] rounded-lg border border-border bg-bg/90 px-3 py-2 text-xs text-text backdrop-blur-sm">
          {seleccion.tipo === 'asignacion' && <p className="font-bold text-highlight">🎯 {seleccion.nombre}</p>}
          {seleccion.tipo === 'fechas' && (
            <p className="font-bold text-highlight">{fechaHoraLocal(seleccion.desde)} — {fechaHoraLocal(seleccion.hasta)}</p>
          )}
          <p>
            {cargando
              ? 'Cargando...'
              : posicionesConFix.length
                ? `Posiciones: ${posicionesConFix.length}`
                : puntoFinal
                  ? `Última posición conocida: ${fechaHoraLocal(puntoFinal.fecha_hora_spot)}`
                  : 'Sin posiciones en este periodo'}
          </p>
          {ultimaActualizacion && (
            <p className="text-text-secondary">Actualizado: {horaLocal(ultimaActualizacion.toISOString())}</p>
          )}
        </div>
      </div>

      {panel === 'tabla' && (
        <div className="rounded-2xl border border-border bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <p className="text-sm font-bold uppercase tracking-wide text-text-secondary">Posiciones</p>
              <button
                type="button"
                onClick={() => descargarCSV(posiciones)}
                disabled={posiciones.length === 0}
                className="rounded-lg border-2 border-highlight px-3 py-1.5 text-xs font-bold text-highlight transition hover:bg-accent disabled:opacity-50"
              >
                📤 Exportar CSV
              </button>
            </div>

            {cargando ? (
              <p className="text-sm text-text-secondary">Cargando...</p>
            ) : posiciones.length === 0 ? (
              <p className="text-sm text-text-secondary">Sin posiciones en este periodo.</p>
            ) : (
              <div className="max-h-80 overflow-auto">
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 bg-card text-xs uppercase text-text-secondary">
                    <tr>
                      <th className="py-2 pr-2">Fecha</th>
                      <th className="py-2 pr-2">Hora</th>
                      <th className="py-2 pr-2">Lat</th>
                      <th className="py-2 pr-2">Lng</th>
                      <th className="py-2 pr-2">Batería</th>
                      <th className="py-2 pr-2">Tipo</th>
                      <th className="py-2">Perímetro</th>
                    </tr>
                  </thead>
                  <tbody>
                    {posiciones.map((p) => (
                      <tr key={p.id} className="border-t border-border">
                        <td className="py-1.5 pr-2 font-mono text-text-secondary">{fechaCorta(p.fecha_hora_spot)}</td>
                        <td className="py-1.5 pr-2 font-mono text-text">{horaLocal(p.fecha_hora_spot)}</td>
                        <td className="py-1.5 pr-2 font-mono text-text-secondary">{Number(p.lat).toFixed(5)}</td>
                        <td className="py-1.5 pr-2 font-mono text-text-secondary">{Number(p.lng).toFixed(5)}</td>
                        <td className="py-1.5 pr-2 text-text">
                          {BATERIA_CONFIG[p.bateria]?.icon} {BATERIA_CONFIG[p.bateria]?.label ?? p.bateria}
                        </td>
                        <td className="py-1.5 pr-2 text-text-secondary">{p.message_type}</td>
                        <td className="py-1.5">
                          {p.dentro_perimetro ? (
                            <span className="text-highlight">✅ Dentro</span>
                          ) : (
                            <span className="font-bold text-error">⚠️ Fuera</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </div>
      )}
    </div>
  )
}
