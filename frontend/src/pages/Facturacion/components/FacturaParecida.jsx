import { formatFecha, formatMoneda } from '../constants'

// Tarjeta de una factura ya registrada que se parece a la que se está revisando.
export default function FacturaParecida({ factura, children }) {
  return (
    <div className="rounded-xl border border-border bg-bg p-3 text-sm">
      <p className="font-semibold text-text">{factura.folio_interno} · {formatMoneda(factura.importe)}</p>
      <p className="break-words text-text-secondary">{factura.concepto} · {factura.numero_factura} · {formatFecha(factura.fecha)}</p>
      <p className="text-xs text-text-secondary">Subida por {factura.registrado_por} · {factura.modulo_origen_display}</p>
      <p className="text-xs text-highlight">{factura.motivo}</p>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        {factura.archivo && <a href={factura.archivo} target="_blank" rel="noreferrer" className="text-highlight underline">Ver factura</a>}
        {children}
      </div>
    </div>
  )
}
