import { useCallback, useEffect, useState } from 'react'

import { getImportables, importarFacturas, vincularFactura } from '../../../api/facturacion'
import { useToast } from '../../../hooks/useToast'
import { formatFecha, formatMoneda } from '../constants'
import FacturaParecida from './FacturaParecida'

const MODULOS = [
  { value: 'inventario', label: '📦 Inventarios' },
  { value: 'proyectos', label: '🏗️ Proyectos' },
  { value: 'flota', label: '🚚 Flota (mantenimiento externo)' },
]

export default function ImportarFacturas() {
  const { showToast } = useToast()
  const [modulo, setModulo] = useState('inventario')
  const [items, setItems] = useState([])
  const [seleccionados, setSeleccionados] = useState([])
  const [loading, setLoading] = useState(true)
  const [importando, setImportando] = useState(false)
  const [motivos, setMotivos] = useState({})

  const cargar = useCallback(async () => {
    setLoading(true)
    setSeleccionados([])
    setMotivos({})
    try {
      const { data } = await getImportables(modulo)
      setItems(data)
    } finally {
      setLoading(false)
    }
  }, [modulo])

  useEffect(() => { cargar() }, [cargar])

  const importables = items.filter((i) => !i.ya_importada)

  const toggle = (id) => {
    setSeleccionados((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const handleImportar = async () => {
    if (seleccionados.length === 0) return
    const sinMotivo = items.find((i) => seleccionados.includes(i.id) && i.posibles_duplicados.length && !motivos[i.id]?.trim())
    if (sinMotivo) {
      showToast(`"${sinMotivo.concepto}" parece repetida: vincúlala o escribe por qué es otra.`, 'alerta')
      return
    }
    setImportando(true)
    try {
      const { data } = await importarFacturas(modulo, seleccionados, motivos)
      showToast(`✅ ${data.length} factura${data.length !== 1 ? 's' : ''} importada${data.length !== 1 ? 's' : ''}`, 'exito')
      cargar()
    } catch (err) {
      showToast(err?.response?.data?.detail || 'No se pudieron importar las facturas seleccionadas.', 'error')
    } finally {
      setImportando(false)
    }
  }

  const vincular = async (item, factura) => {
    try {
      await vincularFactura(factura.id, modulo, item.id)
      showToast(`✅ Vinculada con ${factura.folio_interno}`, 'exito')
      cargar()
    } catch (err) {
      showToast(err?.response?.data?.detail || 'No se pudo vincular.', 'error')
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <label htmlFor="modulo_importar" className="mb-1 block text-sm font-medium text-text-secondary">
          Módulo de origen
        </label>
        <select
          id="modulo_importar"
          value={modulo}
          onChange={(e) => setModulo(e.target.value)}
          style={{ minHeight: '48px' }}
          className="w-full rounded-lg border border-border bg-bg px-4 text-base text-text outline-none focus:border-highlight sm:w-64"
        >
          {MODULOS.map((m) => (
            <option key={m.value} value={m.value}>{m.label}</option>
          ))}
        </select>
      </div>

      {loading && <p className="text-center text-sm text-text-secondary">Cargando compras…</p>}

      {!loading && items.length === 0 && (
        <p className="mt-6 text-center text-sm text-text-secondary">Sin compras con factura adjunta en este módulo.</p>
      )}

      {!loading && items.length > 0 && (
        <div className="flex flex-col gap-2">
          {items.map((item) => (
            <div key={item.id} className="flex flex-col gap-2">
            <label
              className={`flex items-center gap-3 rounded-2xl border p-4 transition ${
                item.ya_importada ? 'border-border opacity-50' : 'border-border hover:border-accent'
              }`}
            >
              <input
                type="checkbox"
                disabled={item.ya_importada || item.posibles_duplicados.some((d) => d.nivel === 'bloqueo')}
                checked={seleccionados.includes(item.id)}
                onChange={() => toggle(item.id)}
                className="h-5 w-5 shrink-0 accent-accent"
              />
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold text-text">{item.concepto}</p>
                <p className="text-xs text-text-secondary">
                  {formatFecha(item.fecha)} · {formatMoneda(item.importe)}
                </p>
                {item.referencia_descripcion && <p className="truncate text-xs text-text-secondary">{item.referencia_descripcion}</p>}
              </div>
              {item.archivo_url && (
                <a
                  href={item.archivo_url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="shrink-0 text-xs text-highlight underline"
                >
                  Ver factura
                </a>
              )}
              {item.ya_importada && (
                <span className="shrink-0 rounded-full border border-highlight/40 bg-highlight/10 px-2 py-1 text-[10px] font-bold text-highlight">
                  Ya importada
                </span>
              )}
            </label>
            {item.posibles_duplicados.length > 0 && (
              <div className="ml-4 flex flex-col gap-2 border-l-2 border-error/60 pl-3">
                <p className="text-sm font-semibold text-text">⚠️ Parece que ya está registrada</p>
                {item.posibles_duplicados.map((d) => (
                  <FacturaParecida key={d.id} factura={d}>
                    <button type="button" onClick={() => vincular(item, d)} className="rounded-lg border border-accent px-3 py-2 text-xs font-bold text-highlight hover:bg-accent">Es la misma, vincular</button>
                  </FacturaParecida>
                ))}
                {item.posibles_duplicados.every((d) => d.nivel !== 'bloqueo') && (
                  <input type="text" maxLength={300} value={motivos[item.id] ?? ''} onChange={(e) => setMotivos((p) => ({ ...p, [item.id]: e.target.value }))}
                    placeholder="¿Es otra factura? Escribe por qué y selecciónala" className="w-full rounded-lg border border-border bg-bg px-4 py-3 text-sm text-text outline-none focus:border-highlight" />
                )}
              </div>
            )}
            </div>
          ))}
        </div>
      )}

      {importables.length > 0 && (
        <button
          type="button"
          onClick={handleImportar}
          disabled={seleccionados.length === 0 || importando}
          style={{ minHeight: '56px' }}
          className="w-full rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {importando ? 'Importando…' : `⬇️ Importar seleccionadas (${seleccionados.length})`}
        </button>
      )}
    </div>
  )
}
