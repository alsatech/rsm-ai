import { useState } from 'react'

import { getListaCompras, getListaComprasFilas } from '../../../api/inventario'
import { useToast } from '../../../hooks/useToast'

const inputClass =
  'w-full rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight'

// Fechas en hora local (toISOString() las movería a UTC y podría correrlas un día).
const iso = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

function rangoPreset(tipo) {
  const hoy = new Date()
  const y = hoy.getFullYear()
  const m = hoy.getMonth()
  if (tipo === 'dia') return [iso(hoy), iso(hoy)]
  if (tipo === 'semana') {
    const lunes = new Date(y, m, hoy.getDate() - ((hoy.getDay() + 6) % 7))
    return [iso(lunes), iso(hoy)]
  }
  if (tipo === 'quincena') {
    return hoy.getDate() <= 15 ? [iso(new Date(y, m, 1)), iso(new Date(y, m, 15))] : [iso(new Date(y, m, 16)), iso(new Date(y, m + 1, 0))]
  }
  return [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))] // mes
}

const PRESETS = [
  ['dia', 'Hoy'],
  ['semana', 'Semana'],
  ['quincena', 'Quincena'],
  ['mes', 'Mes'],
]

export default function ListaComprasAlacena({ onCerrar }) {
  const { showToast } = useToast()
  const [[desde, hasta], setRango] = useState(() => rangoPreset('dia'))
  const [generando, setGenerando] = useState(false)
  const [filas, setFilas] = useState(null) // null = aún no se abre la edición
  const [cargandoFilas, setCargandoFilas] = useState(false)
  const [excluidos, setExcluidos] = useState(() => new Set()) // ids que no se van a comprar

  const rangoValido = () => {
    if (desde && hasta && desde <= hasta) return true
    showToast('Revisa las fechas: la inicial no puede ser posterior a la final.', 'error')
    return false
  }

  // Al cambiar el periodo la lista mostrada deja de corresponder; las marcas se conservan.
  const cambiarRango = (nuevo) => {
    setRango(nuevo)
    setFilas(null)
  }

  const editar = async () => {
    if (!rangoValido()) return
    setCargandoFilas(true)
    try {
      const { data } = await getListaComprasFilas({ desde, hasta })
      setFilas(data)
    } catch {
      showToast('No se pudo cargar la lista.', 'error')
    } finally {
      setCargandoFilas(false)
    }
  }

  const alternar = (id) => {
    setExcluidos((prev) => {
      const siguiente = new Set(prev)
      if (siguiente.has(id)) siguiente.delete(id)
      else siguiente.add(id)
      return siguiente
    })
  }

  const descargar = async () => {
    if (!rangoValido()) return
    setGenerando(true)
    try {
      const params = { desde, hasta }
      if (excluidos.size > 0) params.excluidos = [...excluidos].join(',')
      const { data } = await getListaCompras(params)
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = `lista_compras_alacena_${desde}_${hasta}.pdf`
      link.click()
      URL.revokeObjectURL(url)
    } catch {
      showToast('No se pudo generar la lista de compras.', 'error')
    } finally {
      setGenerando(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-4 sm:items-center">
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-border bg-card p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-bold text-text">🛒 Lista de compras — Alacena</h2>
          <button type="button" onClick={onCerrar} className="px-2 text-text-secondary" aria-label="Cerrar">
            ✕
          </button>
        </div>

        <div className="mb-3 grid grid-cols-4 gap-2">
          {PRESETS.map(([tipo, etiqueta]) => (
            <button
              key={tipo}
              type="button"
              onClick={() => cambiarRango(rangoPreset(tipo))}
              style={{ minHeight: '44px' }}
              className="rounded-lg border border-border text-xs font-semibold text-text-secondary transition hover:border-accent hover:text-text"
            >
              {etiqueta}
            </button>
          ))}
        </div>

        <div className="mb-4 grid grid-cols-2 gap-2">
          <label className="text-xs text-text-secondary">
            Desde
            <input type="date" value={desde} onChange={(e) => cambiarRango([e.target.value, hasta])} className={inputClass} />
          </label>
          <label className="text-xs text-text-secondary">
            Hasta
            <input type="date" value={hasta} onChange={(e) => cambiarRango([desde, e.target.value])} className={inputClass} />
          </label>
        </div>

        <p className="mb-4 text-xs text-text-secondary">
          Comprar = Stock − Existencia al cierre de la fecha final. El consumo es lo que salió dentro del rango.
        </p>

        {filas === null ? (
          <button
            type="button"
            onClick={editar}
            disabled={cargandoFilas}
            style={{ minHeight: '52px' }}
            className="mb-3 w-full rounded-xl border border-accent px-6 text-sm font-bold text-highlight transition hover:bg-accent disabled:opacity-50"
          >
            {cargandoFilas ? 'Cargando…' : '✏️ Editar lista (marcar lo que no se compra)'}
          </button>
        ) : (
          <div className="mb-4">
            <p className="mb-2 text-xs text-text-secondary">
              Toca un producto para marcarlo en rojo como “No comprar”. Toca otra vez para quitarlo.
            </p>
            {filas.length === 0 && (
              <p className="text-sm text-text-secondary">Todo está en stock, no hay nada por comprar.</p>
            )}
            <div className="flex flex-col gap-2">
              {filas.map((f) => {
                const excluido = excluidos.has(f.producto)
                return (
                  <button
                    key={f.producto}
                    type="button"
                    onClick={() => alternar(f.producto)}
                    aria-pressed={excluido}
                    style={{ minHeight: '52px' }}
                    className={`flex items-center justify-between gap-3 rounded-xl border-2 px-3 py-2 text-left ${
                      excluido ? 'border-error bg-error/20' : 'border-border bg-bg'
                    }`}
                  >
                    <span className="min-w-0">
                      <span className="block font-mono text-xs text-text-secondary">{f.codigo}</span>
                      <span className="block truncate text-sm font-semibold text-text">{f.descripcion}</span>
                    </span>
                    <span className={`shrink-0 text-xs font-bold ${excluido ? 'text-error' : 'text-highlight'}`}>
                      {excluido ? 'No comprar' : `Comprar ${Number(f.comprar)}`}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>
        )}

        <button
          type="button"
          onClick={descargar}
          disabled={generando}
          style={{ minHeight: '52px' }}
          className="w-full rounded-xl bg-accent px-6 text-sm font-bold text-highlight transition hover:opacity-90 disabled:opacity-50"
        >
          {generando ? 'Generando…' : '📄 Descargar PDF'}
        </button>
      </div>
    </div>
  )
}
