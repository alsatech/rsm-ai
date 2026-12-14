import { useEffect, useState } from 'react'

import { getDescuentosSemana } from '../../../api/personal'
import { formatMoneda } from '../constants'
import PrestamosEmpleado from './PrestamosEmpleado'

export default function Descuentos({ version }) {
  const [q, setQ] = useState(null)
  useEffect(() => { getDescuentosSemana().then(({ data }) => setQ(data)) }, [version])
  return (
    <div className="flex flex-col gap-4">
      <section className="rounded-2xl border border-border bg-card p-4">
        <h3 className="font-bold text-text">💵 Descuentos de la semana</h3>
        {!q ? <p className="text-sm text-text-secondary">Cargando…</p> : q.descuentos.length === 0 ? (
          <p className="mt-2 text-sm text-text-secondary">No hay préstamos activos.</p>
        ) : (
          <>
            <ul className="mt-3 flex flex-col gap-1 text-sm">
              {q.descuentos.map((d) => (
                <li key={d.prestamo} className="flex justify-between gap-2 text-text"><span>{d.empleado_nombre}</span><span className="font-mono">{formatMoneda(d.descuento)}</span></li>
              ))}
            </ul>
            <p className="mt-3 border-t border-border pt-2 text-right font-mono font-bold text-highlight">Total {formatMoneda(q.total)}</p>
            <p className="mt-1 text-xs text-text-secondary">Al marcar la raya semanal como pagada, estos descuentos se registran solos como abonos.</p>
          </>
        )}
      </section>
      <PrestamosEmpleado />
    </div>
  )
}
