import { useEffect, useState } from 'react'

import { createPersona, getPersonal } from '../../../api/inventario'
import { useAuth } from '../../../hooks/useAuth'
import { useToast } from '../../../hooks/useToast'
import { TIEMPO_COMIDA_LABELS } from '../constants'

const ROLES_DAN_ALTA = ['inventario', 'administrador', 'superadmin']

// Salida de alimentos del personal: solo se pregunta para qué comida fue y quién lo sacó. Lo
// usan "+ Movimiento" (Paso2Detalle) y la salida de Campo (SalidaFacil).
export default function DatosSalidaAlimentos({ tiempoComida, personaId, onTiempoComida, onPersona }) {
  const { user } = useAuth()
  const { showToast } = useToast()
  const [personal, setPersonal] = useState([])
  const [cargando, setCargando] = useState(true)
  const [agregando, setAgregando] = useState(false)
  const [nombreNuevo, setNombreNuevo] = useState('')
  const [guardando, setGuardando] = useState(false)

  useEffect(() => {
    getPersonal()
      .then(({ data }) => setPersonal(data))
      .catch(() => showToast('No se pudo cargar el personal.', 'error'))
      .finally(() => setCargando(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const darDeAlta = async () => {
    if (!nombreNuevo.trim()) return
    setGuardando(true)
    try {
      const { data } = await createPersona({ nombre: nombreNuevo })
      setPersonal((prev) => [...prev, data].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')))
      onPersona(data)
      setNombreNuevo('')
      setAgregando(false)
    } catch (err) {
      showToast(err?.response?.data?.nombre?.[0] || 'No se pudo dar de alta.', 'error')
    } finally {
      setGuardando(false)
    }
  }

  const claseOpcion = (activa) =>
    `rounded-xl border-2 px-2 text-base font-bold transition active:scale-95 ${
      activa ? 'border-highlight bg-highlight/10 text-highlight' : 'border-border text-text hover:border-accent'
    }`

  return (
    <div className="flex flex-col gap-5">
      <div>
        <p className="mb-2 text-sm font-semibold text-text-secondary">¿Para qué se sacó? *</p>
        <div className="grid grid-cols-3 gap-2">
          {Object.entries(TIEMPO_COMIDA_LABELS).map(([valor, etiqueta]) => (
            <button
              key={valor}
              type="button"
              onClick={() => onTiempoComida(valor)}
              style={{ minHeight: '56px' }}
              className={claseOpcion(tiempoComida === valor)}
            >
              {etiqueta}
            </button>
          ))}
        </div>
      </div>

      <div>
        <p className="mb-2 text-sm font-semibold text-text-secondary">¿Quién lo sacó? *</p>
        {cargando && <p className="text-sm text-text-secondary">Cargando personal…</p>}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {personal.map((persona) => (
            <button
              key={persona.id}
              type="button"
              onClick={() => onPersona(persona)}
              style={{ minHeight: '56px' }}
              className={claseOpcion(Number(personaId) === persona.id)}
            >
              {persona.nombre}
            </button>
          ))}
        </div>

        {ROLES_DAN_ALTA.includes(user?.rol) && !agregando && (
          <button
            type="button"
            onClick={() => setAgregando(true)}
            style={{ minHeight: '48px' }}
            className="mt-2 w-full rounded-xl border-2 border-dashed border-accent text-sm font-semibold text-highlight transition hover:bg-card"
          >
            + Dar de alta personal
          </button>
        )}
        {agregando && (
          <div className="mt-2 flex gap-2">
            <input
              value={nombreNuevo}
              onChange={(e) => setNombreNuevo(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && darDeAlta()}
              placeholder="Nombre de la persona"
              maxLength={100}
              autoFocus
              className="min-w-0 flex-1 rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight"
            />
            <button
              type="button"
              onClick={darDeAlta}
              disabled={guardando || !nombreNuevo.trim()}
              className="rounded-xl bg-accent px-4 text-sm font-bold text-highlight disabled:opacity-50"
            >
              {guardando ? 'Guardando…' : 'Agregar'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
