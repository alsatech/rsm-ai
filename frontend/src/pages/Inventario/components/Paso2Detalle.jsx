import { useState } from 'react'

import { useAuth } from '../../../hooks/useAuth'
import { SUGERENCIAS_USO, UNIDAD_LABELS, esProductoCombustible, hoyLocalISO } from '../constants'
import DatosSalidaAlimentos from './DatosSalidaAlimentos'

const inputClass =
  'w-full rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight'
const labelClass = 'mb-1 block text-sm font-medium text-text-secondary'

const ROLES_ASIGNAN_RESPONSABLE = ['inventario', 'administrador', 'superadmin']
// Administración: único que puede registrar una salida con fecha anterior.
const ROLES_CAMBIAN_FECHA = ['administrador', 'superadmin']

export default function Paso2Detalle({ form, setForm, productoSeleccionado, vehiculos, generadores, usuarios }) {
  const { user } = useAuth()
  const puedeAsignarResponsable = ROLES_ASIGNAN_RESPONSABLE.includes(user?.rol)
  const esCombustible = esProductoCombustible(productoSeleccionado)
  const esAlimento = Boolean(productoSeleccionado?.es_alimento_personal)
  const [destinoTipo, setDestinoTipo] = useState(form.generador ? 'generador' : 'vehiculo')

  const handleChange = (campo) => (e) => setForm((prev) => ({ ...prev, [campo]: e.target.value }))

  return (
    <div className="flex flex-col gap-5">
      <div>
        <label className={labelClass} htmlFor="cantidad">
          Cantidad ({UNIDAD_LABELS[productoSeleccionado?.unidad_medida]}) *
        </label>
        <input
          id="cantidad"
          type="number"
          step="0.01"
          min="0.01"
          required
          autoFocus
          value={form.cantidad}
          onChange={handleChange('cantidad')}
          style={{ minHeight: '56px', fontSize: '1.25rem' }}
          className={`${inputClass} text-center font-mono font-bold`}
        />
      </div>

      {ROLES_CAMBIAN_FECHA.includes(user?.rol) && (
        <div>
          <label className={labelClass} htmlFor="fecha_movimiento">Fecha de la salida</label>
          <input
            id="fecha_movimiento"
            type="date"
            max={hoyLocalISO()}
            value={form.fecha_movimiento}
            onChange={handleChange('fecha_movimiento')}
            className={inputClass}
          />
        </div>
      )}

      {esAlimento ? (
        <DatosSalidaAlimentos
          tiempoComida={form.tiempo_comida}
          personaId={form.retirado_por}
          onTiempoComida={(valor) => setForm((prev) => ({ ...prev, tiempo_comida: valor }))}
          onPersona={(persona) =>
            setForm((prev) => ({ ...prev, retirado_por: persona.id, retirado_por_nombre: persona.nombre }))
          }
        />
      ) : (
        <>
          {puedeAsignarResponsable && (
            <div>
              <label className={labelClass} htmlFor="responsable">Responsable</label>
              <select id="responsable" value={form.responsable ?? ''} onChange={handleChange('responsable')} className={inputClass}>
                <option value="">Yo ({user?.nombre})</option>
                {usuarios.map((u) => (
                  <option key={u.id} value={u.id}>{u.nombre}</option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className={labelClass} htmlFor="uso_descripcion">¿Para qué se usará?</label>
            <div className="mb-2 flex flex-wrap gap-2">
              {SUGERENCIAS_USO.map((sugerencia) => (
                <button
                  key={sugerencia}
                  type="button"
                  onClick={() => setForm((prev) => ({ ...prev, uso_descripcion: sugerencia }))}
                  className="rounded-full border border-border px-3 py-1.5 text-xs font-semibold text-text-secondary transition hover:border-accent hover:text-text"
                >
                  {sugerencia}
                </button>
              ))}
            </div>
            <textarea
              id="uso_descripcion"
              rows={2}
              value={form.uso_descripcion}
              onChange={handleChange('uso_descripcion')}
              className={inputClass}
              placeholder="Ej: Revoltura para los saleros"
            />
          </div>

          {esCombustible && (
            <div>
              <label className={labelClass}>
                ¿A qué se le carga? <span className="text-error">*</span>
              </label>
              <div className="mb-2 grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => { setDestinoTipo('vehiculo'); setForm((prev) => ({ ...prev, generador: null })) }}
                  className={`rounded-xl border-2 px-3 py-2 text-sm font-bold transition ${
                    destinoTipo === 'vehiculo'
                      ? 'border-highlight bg-highlight/10 text-highlight'
                      : 'border-border text-text hover:border-accent'
                  }`}
                >
                  🚙 Vehículo
                </button>
                <button
                  type="button"
                  onClick={() => { setDestinoTipo('generador'); setForm((prev) => ({ ...prev, vehiculo: null })) }}
                  className={`rounded-xl border-2 px-3 py-2 text-sm font-bold transition ${
                    destinoTipo === 'generador'
                      ? 'border-highlight bg-highlight/10 text-highlight'
                      : 'border-border text-text hover:border-accent'
                  }`}
                >
                  🔌 Generador
                </button>
              </div>

              {destinoTipo === 'vehiculo' ? (
                <select
                  id="vehiculo"
                  required
                  value={form.vehiculo ?? ''}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, vehiculo: e.target.value ? Number(e.target.value) : null }))
                  }
                  className={inputClass}
                >
                  <option value="">Selecciona un vehículo</option>
                  {vehiculos.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.nombre} — {v.marca} {v.modelo} ({v.placas || 's/placas'})
                    </option>
                  ))}
                </select>
              ) : (
                <select
                  id="generador"
                  required
                  value={form.generador ?? ''}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, generador: e.target.value ? Number(e.target.value) : null }))
                  }
                  className={inputClass}
                >
                  <option value="">Selecciona un generador</option>
                  {generadores.map((g) => (
                    <option key={g.id} value={g.id}>{g.nombre_display}</option>
                  ))}
                </select>
              )}
              <p className="mt-1 text-xs text-text-secondary">
                Obligatorio para registrar salidas de combustible.
              </p>
            </div>
          )}

          <div>
            <label className={labelClass} htmlFor="proyecto_referencia">Proyecto (opcional)</label>
            <input
              id="proyecto_referencia"
              value={form.proyecto_referencia}
              onChange={handleChange('proyecto_referencia')}
              className={inputClass}
              placeholder="Referencia de proyecto, si aplica"
            />
          </div>

          <div>
            <p className={labelClass}>¿Se va a usar todo hoy?</p>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setForm((prev) => ({ ...prev, en_resguardo: false, resguardo_lugar: '' }))}
                style={{ minHeight: '52px' }}
                className={`rounded-xl border-2 text-sm font-bold transition ${
                  form.en_resguardo === false
                    ? 'border-highlight bg-highlight/10 text-highlight'
                    : 'border-border text-text hover:border-accent'
                }`}
              >
                ✅ Sí, todo
              </button>
              <button
                type="button"
                onClick={() => setForm((prev) => ({ ...prev, en_resguardo: true }))}
                style={{ minHeight: '52px' }}
                className={`rounded-xl border-2 text-sm font-bold transition ${
                  form.en_resguardo === true
                    ? 'border-highlight bg-highlight/10 text-highlight'
                    : 'border-border text-text hover:border-accent'
                }`}
              >
                📦 No, queda guardado
              </button>
            </div>
            {form.en_resguardo === true && (
              <input
                value={form.resguardo_lugar}
                onChange={handleChange('resguardo_lugar')}
                placeholder="Ej: Camioneta de Chilo / Bodega del proyecto"
                className={`${inputClass} mt-2`}
              />
            )}
          </div>
        </>
      )}
    </div>
  )
}
