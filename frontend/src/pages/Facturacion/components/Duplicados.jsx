import { useCallback, useEffect, useState } from 'react'

import { getDuplicados, resolverDuplicado } from '../../../api/facturacion'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import FacturaParecida from './FacturaParecida'

const boton = 'rounded-lg border border-accent px-3 py-2 text-xs font-bold text-highlight hover:bg-accent'

export default function Duplicados() {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [pares, setPares] = useState(null)

  const cargar = useCallback(async () => {
    const { data } = await getDuplicados()
    setPares(data)
  }, [])
  useEffect(() => { cargar() }, [cargar])

  const resolver = async (data, mensaje) => {
    try {
      await resolverDuplicado(data)
      showToast(mensaje, 'exito')
      cargar()
    } catch {
      showToast('No se pudo resolver el duplicado.', 'error')
    }
  }

  const conservar = async (queda, sobra) => {
    const ok = await confirm({
      titulo: `¿Conservar ${queda.folio_interno}?`,
      mensaje: `Se elimina ${sobra.folio_interno} y sus compras quedan ligadas a ${queda.folio_interno}.`,
      confirmText: 'Sí, es la misma', cancelText: 'Cancelar', variante: 'peligro',
    })
    if (ok) resolver({ conservar: queda.id, otra: sobra.id, accion: 'unificar' }, 'Facturas unificadas')
  }

  const sonDistintas = (a, b) => {
    const motivo = window.prompt('¿Por qué son facturas distintas?')
    if (motivo?.trim()) resolver({ conservar: a.id, otra: b.id, accion: 'descartar', motivo }, 'Marcadas como distintas')
  }

  if (!pares) return <p className="text-center text-sm text-text-secondary">Buscando duplicados…</p>
  if (pares.length === 0) return <p className="mt-6 text-center text-sm text-text-secondary">✅ No hay posibles duplicados por revisar.</p>

  return (
    <div className="flex flex-col gap-4">
      {pares.map(({ facturas: [a, b] }) => (
        <div key={`${a.id}-${b.id}`} className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-4">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {[[a, b], [b, a]].map(([f, otra]) => (
              <FacturaParecida key={f.id} factura={f}>
                <button type="button" onClick={() => conservar(f, otra)} className={boton}>Es la misma, conservar esta</button>
              </FacturaParecida>
            ))}
          </div>
          <button type="button" onClick={() => sonDistintas(a, b)} style={{ minHeight: '48px' }} className="rounded-xl border border-border text-sm text-text-secondary hover:text-text">
            Son facturas distintas
          </button>
        </div>
      ))}
    </div>
  )
}
