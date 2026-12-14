import { useEffect, useState } from 'react'

import { actualizarCostoMovimiento, getPiezasTaller } from '../../../api/flota'
import SelectorProveedor from '../../../components/SelectorProveedor'
import { useToast } from '../../../hooks/useToast'

const CLASE_INPUT = 'mt-1 w-full rounded-lg border border-flotafg-muted/30 bg-flotabg/60 px-3 py-3 text-base text-flotafg outline-none focus:border-highlight'
const CLASE_LABEL = 'text-xs font-semibold uppercase tracking-wide text-flotafg-muted'

function formatFecha(fecha) {
  if (!fecha) return ''
  const d = new Date(`${fecha}T00:00:00`)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' })
}

// Fecha local en YYYY-MM-DD (toISOString daría el día siguiente por la tarde en México).
function estadoVacio() {
  return {
    fecha: new Date().toLocaleDateString('en-CA'),
    concepto: '',
    solicitado_por: '',
    motivo: '',
    tipo_mantenimiento: 'interno',
    costo: '',
    proveedor: '',
    archivo: null, // factura/comprobante: se sube aparte porque el registro va en JSON
    uso_piezas: false,
    piezas_items: [], // [{ producto, codigo, descripcion, unidad, stock, cantidad }]
  }
}

function SelectorPiezas({ items, onChange, vehiculoId }) {
  const [disponibles, setDisponibles] = useState([])
  const [busqueda, setBusqueda] = useState('')
  const [cargando, setCargando] = useState(true)

  useEffect(() => {
    const t = setTimeout(() => {
      getPiezasTaller({ q: busqueda || undefined, vehiculo: vehiculoId })
        .then(({ data }) => setDisponibles(data))
        .finally(() => setCargando(false))
    }, 250)
    return () => clearTimeout(t)
  }, [busqueda, vehiculoId])

  const elegidos = new Set(items.map((i) => i.producto))
  const agregar = (p) => onChange([...items, { producto: p.id, codigo: p.codigo, descripcion: p.descripcion, unidad: p.unidad, stock: Number(p.stock_actual), cantidad: '1' }])
  const cambiar = (id, cantidad) => onChange(items.map((i) => (i.producto === id ? { ...i, cantidad } : i)))
  const quitar = (id) => onChange(items.filter((i) => i.producto !== id))

  return (
    <div className="flex flex-col gap-2">
      <p className={CLASE_LABEL}>Piezas usadas (del Taller)</p>
      {items.map((i) => (
        <div key={i.producto} className="flex items-center gap-2 rounded-lg border border-flotafg-muted/20 p-2">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-flotafg">{i.descripcion}</p>
            <p className="text-xs text-flotafg-muted">{i.codigo} · hay {i.stock} {i.unidad}</p>
          </div>
          <input
            type="number" inputMode="decimal" min="0.01" max={i.stock} step="any" value={i.cantidad}
            onChange={(e) => cambiar(i.producto, e.target.value)} aria-label={`Cantidad de ${i.descripcion}`}
            className="w-20 rounded-lg border border-flotafg-muted/30 bg-flotabg/60 px-2 py-2 text-center text-base text-flotafg outline-none focus:border-highlight"
          />
          <button type="button" onClick={() => quitar(i.producto)} aria-label="Quitar pieza" className="px-2 text-flotafg-muted hover:text-red-400">✕</button>
        </div>
      ))}
      <input type="text" value={busqueda} onChange={(e) => setBusqueda(e.target.value)} placeholder="Buscar pieza por nombre o código…" className={CLASE_INPUT} />
      <div className="max-h-52 overflow-y-auto rounded-lg border border-flotafg-muted/20">
        {cargando && <p className="p-3 text-center text-xs text-flotafg-muted">Cargando piezas del Taller…</p>}
        {!cargando && disponibles.filter((p) => !elegidos.has(p.id)).length === 0 && (
          <p className="p-3 text-center text-xs text-flotafg-muted">No hay piezas con existencia en el Taller{busqueda && ' para esa búsqueda'}.</p>
        )}
        {disponibles.filter((p) => !elegidos.has(p.id)).map((p) => (
          <button key={p.id} type="button" onClick={() => agregar(p)} style={{ minHeight: '48px' }}
            className="flex w-full items-center justify-between gap-2 border-b border-flotafg-muted/10 px-3 py-2 text-left last:border-0 hover:bg-flotafg-muted/10">
            <span className="min-w-0">
              <span className="block truncate text-sm text-flotafg">{p.descripcion}</span>
              <span className="text-xs text-flotafg-muted">{p.codigo}</span>
            </span>
            <span className="shrink-0 text-xs text-highlight">{Number(p.stock_actual)} {p.unidad}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

function FacturaMantenimiento({ mov, puedeEditar, onSubida }) {
  const { showToast } = useToast()
  const [subiendo, setSubiendo] = useState(false)
  if (mov.factura_url) {
    return <a href={mov.factura_url} target="_blank" rel="noreferrer" className="mt-0.5 inline-block text-xs text-highlight underline">Ver factura</a>
  }
  if (!puedeEditar) return <p className="mt-0.5 text-xs text-flotafg-muted/70">Sin factura</p>
  const subir = async (e) => {
    const archivo = e.target.files?.[0]
    if (!archivo) return
    setSubiendo(true)
    try {
      const fd = new FormData()
      fd.append('factura', archivo)
      await actualizarCostoMovimiento(mov.id, fd)
      showToast('✅ Factura guardada', 'exito')
      onSubida?.()
    } catch {
      showToast('No se pudo subir la factura.', 'error')
    } finally {
      setSubiendo(false)
    }
  }
  return (
    <label className="mt-1 block text-xs text-highlight">
      {subiendo ? 'Subiendo…' : '📎 Subir factura'}
      <input type="file" accept="image/*,application/pdf" onChange={subir} disabled={subiendo} className="hidden" />
    </label>
  )
}

export default function BitacoraMovimientos({ vehiculoId, movimientos, puedeRegistrar, onRegistrar, onActualizado, guardando }) {
  const [mostrarForm, setMostrarForm] = useState(false)
  const [form, setForm] = useState(estadoVacio)

  const handleChange = (campo) => (e) => setForm((prev) => ({ ...prev, [campo]: e.target.value }))

  const cerrar = () => {
    setForm(estadoVacio())
    setMostrarForm(false)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const { piezas_items: items, archivo, ...resto } = form
    const externo = form.tipo_mantenimiento === 'externo'
    const payload = {
      ...resto,
      costo: externo ? form.costo : null,
      proveedor: externo ? form.proveedor : null,
      piezas_items: form.uso_piezas ? items.map((i) => ({ producto: i.producto, cantidad: i.cantidad })) : [],
    }
    if (await onRegistrar(payload, externo ? archivo : null)) cerrar()
  }

  return (
    <div className="flex flex-col gap-3">
      {puedeRegistrar && !mostrarForm && (
        <button
          type="button"
          onClick={() => setMostrarForm(true)}
          style={{ minHeight: '48px' }}
          className="flota-cta-primary rounded-xl text-sm"
        >
          + Registrar mantenimiento
        </button>
      )}

      {mostrarForm && (
        <form onSubmit={handleSubmit} className="flex flex-col gap-3 rounded-xl border border-flotafg-muted/20 bg-flotabg/50 p-3">
          <div>
            <label className={CLASE_LABEL} htmlFor="mov-fecha">Fecha</label>
            <input id="mov-fecha" type="date" required value={form.fecha} onChange={handleChange('fecha')} className={CLASE_INPUT} />
          </div>

          <div>
            <label className={CLASE_LABEL} htmlFor="mov-concepto">Concepto — ¿a qué se le dio mantenimiento?</label>
            <input
              id="mov-concepto"
              type="text"
              required
              maxLength={200}
              placeholder="Ej. Frenos delanteros"
              value={form.concepto}
              onChange={handleChange('concepto')}
              className={CLASE_INPUT}
            />
          </div>

          <div>
            <label className={CLASE_LABEL} htmlFor="mov-solicito">¿Quién lo solicitó?</label>
            <input
              id="mov-solicito"
              type="text"
              required
              maxLength={150}
              placeholder="Nombre de quien lo pidió"
              value={form.solicitado_por}
              onChange={handleChange('solicitado_por')}
              className={CLASE_INPUT}
            />
          </div>

          <div>
            <label className={CLASE_LABEL} htmlFor="mov-motivo">¿Por qué?</label>
            <textarea
              id="mov-motivo"
              rows={2}
              required
              placeholder="Motivo del mantenimiento"
              value={form.motivo}
              onChange={handleChange('motivo')}
              className={CLASE_INPUT}
            />
          </div>

          <div>
            <p className={CLASE_LABEL}>Tipo de mantenimiento</p>
            <div className="mt-1 grid grid-cols-2 gap-2">
              {[{ valor: 'interno', label: '🔧 Interno' }, { valor: 'externo', label: '🏪 Externo' }].map((op) => (
                <button
                  key={op.valor}
                  type="button"
                  aria-pressed={form.tipo_mantenimiento === op.valor}
                  onClick={() => setForm((prev) => ({ ...prev, tipo_mantenimiento: op.valor }))}
                  style={{ minHeight: '48px' }}
                  className={`rounded-xl border-2 text-base font-bold transition ${
                    form.tipo_mantenimiento === op.valor ? 'flota-cta-primary border-transparent' : 'border-flotafg-muted/30 text-flotafg-muted'
                  }`}
                >
                  {op.label}
                </button>
              ))}
            </div>
          </div>

          {form.tipo_mantenimiento === 'externo' && (
            <div className="flex flex-col gap-3 rounded-xl border border-flotafg-muted/20 p-3">
              <SelectorProveedor
                label="Taller o mecánico *"
                tipoAlta="servicio"
                value={form.proveedor}
                onChange={(proveedor) => setForm((prev) => ({ ...prev, proveedor }))}
              />
              <div>
                <label className={CLASE_LABEL} htmlFor="mov-costo">Costo del mantenimiento (MXN) *</label>
                <input id="mov-costo" type="number" inputMode="decimal" min="0.01" step="0.01" required value={form.costo} onChange={handleChange('costo')} className={CLASE_INPUT} placeholder="0.00" />
              </div>
              <div>
                <label className={CLASE_LABEL} htmlFor="mov-factura">Factura o comprobante (opcional, se puede subir después)</label>
                <input id="mov-factura" type="file" accept="image/*,application/pdf" onChange={(e) => setForm((prev) => ({ ...prev, archivo: e.target.files?.[0] ?? null }))} className="mt-1 w-full text-sm text-flotafg-muted" />
              </div>
            </div>
          )}

          <div>
            <p className={CLASE_LABEL}>¿Se usaron piezas?</p>
            <div className="mt-1 grid grid-cols-2 gap-2">
              {[{ valor: true, label: 'Sí' }, { valor: false, label: 'No' }].map((op) => (
                <button
                  key={op.label}
                  type="button"
                  aria-pressed={form.uso_piezas === op.valor}
                  onClick={() => setForm((prev) => ({ ...prev, uso_piezas: op.valor }))}
                  style={{ minHeight: '48px' }}
                  className={`rounded-xl border-2 text-base font-bold transition ${
                    form.uso_piezas === op.valor
                      ? 'flota-cta-primary border-transparent'
                      : 'border-flotafg-muted/30 text-flotafg-muted'
                  }`}
                >
                  {op.label}
                </button>
              ))}
            </div>
          </div>

          {form.uso_piezas && <SelectorPiezas vehiculoId={vehiculoId} items={form.piezas_items} onChange={(piezas_items) => setForm((prev) => ({ ...prev, piezas_items }))} />}

          <div className="mt-1 flex gap-2">
            <button
              type="button"
              onClick={cerrar}
              style={{ minHeight: '44px' }}
              className="flex-1 rounded-xl border border-flotafg-muted/30 text-sm font-semibold text-flotafg-muted transition hover:text-flotafg"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={guardando || (form.tipo_mantenimiento === 'externo' && (!form.proveedor || !(Number(form.costo) > 0))) || (form.uso_piezas && (form.piezas_items.length === 0 || form.piezas_items.some((i) => !(Number(i.cantidad) > 0))))}
              style={{ minHeight: '44px' }}
              className="flota-cta-primary flex-1 rounded-xl text-sm disabled:opacity-60"
            >
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      )}

      {movimientos.length === 0 ? (
        <p className="py-4 text-center text-sm text-flotafg-muted">Sin mantenimientos registrados.</p>
      ) : (
        <div className="flex flex-col gap-2">
          {movimientos.map((m, idx) => (
            <div
              key={m.id}
              style={{ animationDelay: `${idx * 30}ms` }}
              className="flota-fade-in rounded-xl border border-flotafg-muted/20 bg-flotabg/50 px-3 py-2"
            >
              <div className="flex items-start justify-between gap-2">
                <p className="text-sm font-semibold text-flotafg">{m.concepto}</p>
                <p className="shrink-0 text-xs text-flotafg-muted">{formatFecha(m.fecha)}</p>
              </div>
              <p className="mt-1 text-xs text-flotafg-muted">Solicitó: {m.solicitado_por}</p>
              <p className="mt-0.5 text-xs text-flotafg-muted">Motivo: {m.motivo}</p>
              <p className="mt-0.5 text-xs text-flotafg-muted">
                Piezas usadas:{' '}
                {m.piezas_usadas?.length > 0
                  ? m.piezas_usadas.map((p) => `${Number(p.cantidad)} × ${p.descripcion} (${p.codigo})`).join(', ')
                  : m.piezas ? m.piezas : 'No'}
              </p>
              <p className="mt-0.5 text-xs text-flotafg-muted">
                {m.tipo_mantenimiento === 'externo'
                  ? `Externo — ${m.proveedor_nombre ?? 'sin taller'} · $${Number(m.costo).toLocaleString('es-MX', { minimumFractionDigits: 2 })}`
                  : 'Interno'}
              </p>
              {m.tipo_mantenimiento === 'externo' && (
                <FacturaMantenimiento mov={m} puedeEditar={puedeRegistrar} onSubida={onActualizado} />
              )}
              <p className="mt-1 text-[11px] text-flotafg-muted/70">
                Registró: {m.registrado_por_detalle?.nombre ?? '—'}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
