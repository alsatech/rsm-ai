import { useEffect, useState } from 'react'

import { getExistencias, getHistorialPDF, getMovimientos, getUbicaciones } from '../../../api/inventario'
import { useAuth } from '../../../hooks/useAuth'
import { useToast } from '../../../hooks/useToast'
import { UBICACION_LABELS, UNIDAD_LABELS, hoyLocalISO } from '../constants'

const inputClass =
  'w-full rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight'

const ROLES_EXPORTAN = ['inventario', 'administrador', 'superadmin']

// Cada tipo se muestra por separado y se pueden combinar para armar el reporte.
const SECCIONES = [
  { tipo: 'entrada', titulo: '📥 Entradas' },
  { tipo: 'salida', titulo: '📤 Salidas' },
  { tipo: 'ajuste', titulo: '🔧 Ajustes' },
]

// No es un tipo de movimiento: es el inventario al cierre de la fecha final.
const EXISTENCIAS = { tipo: 'existencias', titulo: '📦 Existencias' }

function inicioDeMesISO() {
  return `${hoyLocalISO().slice(0, 8)}01`
}

function descargarArchivo(blob, nombre) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = nombre
  link.click()
  URL.revokeObjectURL(url)
}

function formatFecha(fecha) {
  return new Date(`${fecha}T00:00:00`).toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' })
}

function destino(m) {
  if (m.retirado_por_detalle) return `Lo sacó: ${m.retirado_por_detalle.nombre}`
  return m.vehiculo_codigo || m.proyecto_referencia || ''
}

function exportarCSV(movimientos, sufijo) {
  const encabezados = [
    'Fecha', 'Código', 'Descripción', 'Ubicación', 'Tipo', 'Cantidad', 'Existencia', 'Responsable', 'Uso/Origen',
    'Destino / quién sacó', 'Estado',
  ]
  const filas = movimientos.map((m) => [
    m.fecha_movimiento,
    m.producto_detalle?.codigo,
    m.producto_detalle?.descripcion,
    UBICACION_LABELS[m.producto_detalle?.ubicacion_detalle?.nombre] ?? m.producto_detalle?.ubicacion_detalle?.nombre_display,
    m.tipo,
    m.cantidad,
    m.rechazado ? '' : m.stock_resultante,
    m.responsable_detalle?.nombre,
    m.uso_descripcion?.replace(/\n/g, ' '),
    destino(m),
    m.rechazado ? 'Cancelado' : m.validado ? 'Validado' : 'Vigente',
  ])
  const csv = [encabezados, ...filas]
    .map((fila) => fila.map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))
    .join('\n')
  // BOM para que Excel respete acentos y eñes.
  const blob = new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8;' })
  descargarArchivo(blob, `${sufijo}_inventario_${hoyLocalISO()}.csv`)
}

function TablaMovimientos({ movimientos }) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-border">
      <table className="w-full text-left text-sm">
        <thead className="bg-card text-xs text-text-secondary">
          <tr>
            <th className="px-3 py-2">Fecha</th>
            <th className="px-3 py-2">Producto</th>
            <th className="px-3 py-2">Ubicación</th>
            <th className="px-3 py-2">Cantidad</th>
            <th className="px-3 py-2">Existencia</th>
            <th className="px-3 py-2">Para qué</th>
            <th className="px-3 py-2">Responsable</th>
            <th className="px-3 py-2">Estado</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {movimientos.map((m) => (
            <tr key={m.id} className="text-text">
              <td className="whitespace-nowrap px-3 py-2 text-xs text-text-secondary">{formatFecha(m.fecha_movimiento)}</td>
              <td className="px-3 py-2">
                <p className="font-mono text-xs text-text-secondary">{m.producto_detalle?.codigo}</p>
                <p className="font-semibold">{m.producto_detalle?.descripcion}</p>
              </td>
              <td className="px-3 py-2 text-xs text-text-secondary">
                {UBICACION_LABELS[m.producto_detalle?.ubicacion_detalle?.nombre]
                  ?? m.producto_detalle?.ubicacion_detalle?.nombre_display}
              </td>
              <td className="whitespace-nowrap px-3 py-2 font-mono">
                {m.cantidad} {UNIDAD_LABELS[m.producto_detalle?.unidad_medida]}
              </td>
              <td className="whitespace-nowrap px-3 py-2 font-mono text-highlight">
                {m.rechazado ? '—' : Number(m.stock_resultante)}
              </td>
              <td className="min-w-40 px-3 py-2 text-xs text-text-secondary">
                {m.uso_descripcion && <p>{m.uso_descripcion}</p>}
                {destino(m) && <p className="font-semibold text-text">{destino(m)}</p>}
              </td>
              <td className="px-3 py-2 text-xs text-text-secondary">{m.responsable_detalle?.nombre}</td>
              <td className="px-3 py-2 text-xs">
                {m.rechazado ? (
                  <span className="text-error">Cancelado</span>
                ) : m.validado ? (
                  <span className="text-highlight">Validado</span>
                ) : (
                  <span className="text-text-secondary">Vigente</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function TablaExistencias({ existencias }) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-border">
      <table className="w-full text-left text-sm">
        <thead className="bg-card text-xs text-text-secondary">
          <tr>
            <th className="px-3 py-2">Producto</th>
            <th className="px-3 py-2">Ubicación</th>
            <th className="px-3 py-2">Existencia</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {existencias.map((e) => (
            <tr key={e.producto} className="text-text">
              <td className="px-3 py-2">
                <p className="font-mono text-xs text-text-secondary">{e.codigo}</p>
                <p className="font-semibold">{e.descripcion}</p>
              </td>
              <td className="px-3 py-2 text-xs text-text-secondary">
                {UBICACION_LABELS[e.ubicacion] ?? e.ubicacion_display}
              </td>
              <td className="whitespace-nowrap px-3 py-2 font-mono text-highlight">
                {Number(e.existencia)} {UNIDAD_LABELS[e.unidad_medida]}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function HistorialMovimientos({ onVolver }) {
  const { user } = useAuth()
  const { showToast } = useToast()
  const [movimientos, setMovimientos] = useState([])
  const [existencias, setExistencias] = useState([])
  const [ubicaciones, setUbicaciones] = useState([])
  const [loading, setLoading] = useState(true)
  const [generando, setGenerando] = useState(false)
  const [desde, setDesde] = useState(inicioDeMesISO)
  const [hasta, setHasta] = useState(hoyLocalISO)
  const [seleccion, setSeleccion] = useState([]) // vacío = Todos
  const [ubicacion, setUbicacion] = useState('')

  const puedeExportar = ROLES_EXPORTAN.includes(user?.rol)
  const rangoValido = Boolean(desde && hasta && desde <= hasta)
  const opciones = puedeExportar ? [...SECCIONES, EXISTENCIAS] : SECCIONES

  useEffect(() => {
    if (!rangoValido) return undefined
    let vigente = true // evita que una respuesta vieja pise a la del filtro actual
    const cargar = async () => {
      setLoading(true)
      const filtroUbicacion = ubicacion ? { ubicacion } : {}
      try {
        const [respMovimientos, respExistencias] = await Promise.all([
          getMovimientos({ desde, hasta, ...filtroUbicacion }),
          puedeExportar ? getExistencias({ hasta, ...filtroUbicacion }) : { data: [] },
        ])
        if (!vigente) return
        setMovimientos(respMovimientos.data)
        setExistencias(respExistencias.data)
      } catch {
        if (!vigente) return
        setMovimientos([])
        setExistencias([])
        showToast('No se pudo cargar el historial.', 'error')
      } finally {
        if (vigente) setLoading(false)
      }
    }
    cargar()
    return () => { vigente = false }
  }, [desde, hasta, ubicacion, rangoValido, puedeExportar, showToast])

  useEffect(() => {
    getUbicaciones().then(({ data }) => setUbicaciones(data)).catch(() => setUbicaciones([]))
  }, [])

  const alternar = (tipo) =>
    setSeleccion((prev) => (prev.includes(tipo) ? prev.filter((t) => t !== tipo) : [...prev, tipo]))

  const delTipo = (t) => movimientos.filter((m) => m.tipo === t)
  const elegida = (t) => seleccion.length === 0 || seleccion.includes(t)
  const movimientosVisibles = movimientos.filter((m) => elegida(m.tipo))
  const verExistencias = puedeExportar && elegida(EXISTENCIAS.tipo)
  const total = movimientosVisibles.length + (verExistencias ? existencias.length : 0)
  // En "Todos" se omiten los tipos sin registros; si se eligió uno a propósito, se muestra vacío.
  const secciones = SECCIONES.filter((s) => (seleccion.length ? seleccion.includes(s.tipo) : delTipo(s.tipo).length > 0))

  const descargarPDF = async () => {
    setGenerando(true)
    try {
      const params = { desde, hasta }
      if (ubicacion) params.ubicacion = ubicacion
      if (seleccion.length) params.secciones = seleccion.join(',')
      const { data } = await getHistorialPDF(params)
      descargarArchivo(data, `inventario_${desde}_${hasta}.pdf`)
    } catch {
      showToast('No se pudo generar el PDF.', 'error')
    } finally {
      setGenerando(false)
    }
  }

  return (
    <div className="min-h-svh bg-bg pb-10">
      <header className="sticky top-0 z-10 border-b border-border bg-bg px-4 py-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onVolver}
            className="flex h-10 w-10 items-center justify-center rounded-full border border-border text-text-secondary hover:border-accent hover:text-text"
          >
            ←
          </button>
          <div>
            <h1 className="font-bold text-highlight">Historial de movimientos</h1>
            <p className="text-xs text-text-secondary">
              {movimientosVisibles.length} movimiento{movimientosVisibles.length !== 1 ? 's' : ''}
              {verExistencias && ` · ${existencias.length} producto${existencias.length !== 1 ? 's' : ''}`}
            </p>
          </div>
        </div>
      </header>

      <div className="px-4 py-5">
        <p className="mb-2 text-xs text-text-secondary">Puedes combinar varios apartados.</p>
        <div className="mb-3 grid grid-cols-3 gap-2 sm:grid-cols-5">
          {[{ tipo: '', titulo: 'Todos' }, ...opciones].map((s) => {
            const activo = s.tipo ? seleccion.includes(s.tipo) : seleccion.length === 0
            return (
              <button
                key={s.tipo}
                type="button"
                onClick={() => (s.tipo ? alternar(s.tipo) : setSeleccion([]))}
                aria-pressed={activo}
                style={{ minHeight: '52px' }}
                className={`rounded-xl border-2 px-1 text-xs font-bold transition sm:text-sm ${
                  activo
                    ? 'border-highlight bg-highlight/10 text-highlight'
                    : 'border-border text-text-secondary hover:border-accent'
                }`}
              >
                {s.titulo}
                {s.tipo && (
                  <span className="block font-mono">
                    {s.tipo === EXISTENCIAS.tipo ? existencias.length : delTipo(s.tipo).length}
                  </span>
                )}
              </button>
            )
          })}
        </div>

        <div className="mb-2 grid grid-cols-2 gap-2">
          <label className="text-xs text-text-secondary">
            Desde
            <input type="date" value={desde} onChange={(e) => setDesde(e.target.value)} className={inputClass} />
          </label>
          <label className="text-xs text-text-secondary">
            Hasta
            <input type="date" value={hasta} onChange={(e) => setHasta(e.target.value)} className={inputClass} />
          </label>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
          <select value={ubicacion} onChange={(e) => setUbicacion(e.target.value)} className={`col-span-2 sm:w-auto ${inputClass}`}>
            <option value="">Todas las ubicaciones</option>
            {ubicaciones.map((u) => (
              <option key={u.id} value={u.id}>{UBICACION_LABELS[u.nombre] ?? u.nombre_display}</option>
            ))}
          </select>
          {puedeExportar && (
            <>
              <button
                type="button"
                onClick={descargarPDF}
                disabled={generando || !rangoValido}
                style={{ minHeight: '48px' }}
                className="rounded-xl bg-accent px-4 text-sm font-bold text-highlight transition hover:opacity-90 disabled:opacity-50"
              >
                {generando ? 'Generando…' : '📄 Descargar PDF'}
              </button>
              <button
                type="button"
                onClick={() => exportarCSV(movimientosVisibles, 'movimientos')}
                disabled={!rangoValido || loading || movimientosVisibles.length === 0}
                style={{ minHeight: '48px' }}
                className="rounded-xl border border-accent px-4 text-sm font-bold text-highlight transition hover:bg-accent disabled:opacity-50"
              >
                ⬇️ Exportar CSV
              </button>
            </>
          )}
        </div>

        {!rangoValido && (
          <p className="text-center text-sm text-error">
            Revisa las fechas: la inicial no puede ser posterior a la final.
          </p>
        )}

        {rangoValido && loading && <p className="text-center text-sm text-text-secondary">Cargando…</p>}

        {rangoValido && !loading && total === 0 && (
          <div className="mt-12 flex flex-col items-center gap-3 text-center">
            <span className="text-5xl">📜</span>
            <p className="text-text-secondary">Sin registros con estos filtros.</p>
          </div>
        )}

        {rangoValido && !loading && total > 0 && (
          <div className="flex flex-col gap-6">
            {secciones.map((s) => (
              <section key={s.tipo}>
                <h2 className="mb-2 font-bold text-text">{s.titulo}</h2>
                {delTipo(s.tipo).length > 0 ? (
                  <TablaMovimientos movimientos={delTipo(s.tipo)} />
                ) : (
                  <p className="text-sm text-text-secondary">Sin registros en este periodo.</p>
                )}
              </section>
            ))}
            {verExistencias && existencias.length > 0 && (
              <section>
                <h2 className="mb-2 font-bold text-text">
                  {EXISTENCIAS.titulo} al {formatFecha(hasta)}
                </h2>
                <TablaExistencias existencias={existencias} />
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
