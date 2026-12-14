import { useEffect, useState } from 'react'

import { getResumenRH } from '../../../api/personal'
import { formatFecha, formatMoneda } from '../constants'

function Tarjeta({ titulo, icono, children, vacio }) {
  return (
    <section className="rounded-2xl border border-border bg-card p-4">
      <h3 className="mb-3 font-bold text-text">{icono} {titulo}</h3>
      {children?.length === 0 || !children ? <p className="text-sm text-text-secondary">{vacio}</p> : <ul className="flex flex-col gap-2 text-sm">{children}</ul>}
    </section>
  )
}

export default function ResumenRH({ onAbrirEmpleado }) {
  const [d, setD] = useState(null)
  useEffect(() => { getResumenRH().then(({ data }) => setD(data)) }, [])
  if (!d) return <p className="text-center text-sm text-text-secondary">Cargando…</p>
  const a = d.alertas
  const fila = (key, x, texto, urgente) => (
    <li key={key} className="flex items-center justify-between gap-2">
      <button type="button" onClick={() => onAbrirEmpleado(x.empleado_id)} className="text-left text-text hover:text-highlight">{x.empleado}{texto && <span className="text-text-secondary"> · {texto}</span>}</button>
      <span className={`shrink-0 text-xs ${urgente ? 'text-error' : 'text-text-secondary'}`}>{formatFecha(x.fecha)}</span>
    </li>
  )
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-3 gap-3 text-center">
        {[['Activos', d.activos], ['Bajas', d.bajas], ['Préstamos', formatMoneda(d.saldo_prestamos)]].map(([l, v]) => (
          <div key={l} className="rounded-2xl border border-border bg-card p-3"><p className="text-xl font-bold text-highlight">{v}</p><p className="text-xs text-text-secondary">{l}</p></div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Tarjeta titulo="Cumpleaños (30 días)" icono="🎂" vacio="Ninguno próximamente.">{a.cumpleanos.map((x, i) => fila(i, x, `${x.cumple} años`))}</Tarjeta>
        <Tarjeta titulo="Aniversarios laborales" icono="🎉" vacio="Ninguno próximamente.">{a.aniversarios.map((x, i) => fila(i, x, `${x.anios} año(s)`))}</Tarjeta>
        <Tarjeta titulo="Documentos por vencer" icono="📄" vacio="Todo vigente.">{a.documentos_por_vencer.map((x, i) => fila(i, x, x.detalle, x.vencido))}</Tarjeta>
        <Tarjeta titulo="Capacitaciones por vencer" icono="🎓" vacio="Todo vigente.">{a.capacitaciones_por_vencer.map((x, i) => fila(i, x, x.detalle, x.vencido))}</Tarjeta>
      </div>
      <Tarjeta titulo="Expedientes incompletos" icono="⚠️" vacio="Todos los expedientes tienen sus datos clave.">
        {a.expedientes_incompletos.map((x) => (
          <li key={x.empleado_id}>
            <button type="button" onClick={() => onAbrirEmpleado(x.empleado_id)} className="text-left text-text hover:text-highlight">{x.empleado}</button>
            <span className="text-text-secondary"> · falta: {x.faltan.join(', ')}</span>
          </li>
        ))}
      </Tarjeta>
    </div>
  )
}
