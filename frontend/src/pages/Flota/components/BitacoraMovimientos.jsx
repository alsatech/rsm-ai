import { useState } from 'react'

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
    requirio_compra: false,
    piezas: '',
  }
}

export default function BitacoraMovimientos({ movimientos, puedeRegistrar, onRegistrar, guardando }) {
  const [mostrarForm, setMostrarForm] = useState(false)
  const [form, setForm] = useState(estadoVacio)

  const handleChange = (campo) => (e) => setForm((prev) => ({ ...prev, [campo]: e.target.value }))

  const cerrar = () => {
    setForm(estadoVacio())
    setMostrarForm(false)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (await onRegistrar(form)) cerrar()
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
          + Registrar movimiento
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
            <p className={CLASE_LABEL}>¿Se requirió compra de piezas?</p>
            <div className="mt-1 grid grid-cols-2 gap-2">
              {[{ valor: true, label: 'Sí' }, { valor: false, label: 'No' }].map((op) => (
                <button
                  key={op.label}
                  type="button"
                  aria-pressed={form.requirio_compra === op.valor}
                  onClick={() => setForm((prev) => ({ ...prev, requirio_compra: op.valor }))}
                  style={{ minHeight: '48px' }}
                  className={`rounded-xl border-2 text-base font-bold transition ${
                    form.requirio_compra === op.valor
                      ? 'flota-cta-primary border-transparent'
                      : 'border-flotafg-muted/30 text-flotafg-muted'
                  }`}
                >
                  {op.label}
                </button>
              ))}
            </div>
          </div>

          {form.requirio_compra && (
            <div>
              <label className={CLASE_LABEL} htmlFor="mov-piezas">¿Qué piezas se compraron?</label>
              <textarea
                id="mov-piezas"
                rows={2}
                required
                placeholder="Ej. 2 balatas, 1 litro de líquido de frenos"
                value={form.piezas}
                onChange={handleChange('piezas')}
                className={CLASE_INPUT}
              />
            </div>
          )}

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
              disabled={guardando}
              style={{ minHeight: '44px' }}
              className="flota-cta-primary flex-1 rounded-xl text-sm disabled:opacity-60"
            >
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      )}

      {movimientos.length === 0 ? (
        <p className="py-4 text-center text-sm text-flotafg-muted">Sin movimientos registrados.</p>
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
                Compra de piezas: {m.requirio_compra ? `Sí — ${m.piezas}` : 'No'}
              </p>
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
