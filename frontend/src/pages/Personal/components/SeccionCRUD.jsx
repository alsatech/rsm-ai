import { useCallback, useEffect, useState } from 'react'

import { abrirArchivo, borrarRecurso, crearRecurso, editarRecurso, listarRecurso, mensajeError } from '../../../api/personal'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import { btnPrimario, btnSecundario, inputClass } from '../constants'

/**
 * Lista + alta/edición genérica para un recurso hijo de empleado.
 * campos: [{ name, label, type: text|number|date|select|checkbox|file, options, required, placeholder, default }]
 * renderItem(item) → contenido de la tarjeta; archivoUrl(item) → url autenticada opcional.
 */
export default function SeccionCRUD({ recurso, empleadoId, titulo, vacio, campos, renderItem, archivoUrl, onCambio, nuevoLabel }) {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [items, setItems] = useState([])
  const [cargando, setCargando] = useState(true)
  const [editando, setEditando] = useState(null) // null | 'nuevo' | item
  const [valores, setValores] = useState({})
  const [guardando, setGuardando] = useState(false)

  const conArchivo = campos.some((c) => c.type === 'file')

  const cargar = useCallback(async () => {
    setCargando(true)
    try {
      const { data } = await listarRecurso(recurso, { empleado: empleadoId })
      setItems(data)
    } finally {
      setCargando(false)
    }
  }, [recurso, empleadoId])

  useEffect(() => { cargar() }, [cargar])

  const abrirForm = (item) => {
    const base = {}
    campos.forEach((c) => {
      base[c.name] = item ? (item[c.name] ?? '') : (c.default ?? (c.type === 'checkbox' ? false : ''))
    })
    setValores(base)
    setEditando(item ?? 'nuevo')
  }

  const faltan = campos.some((c) => c.required && !valores[c.name] && valores[c.name] !== 0)

  const guardar = async () => {
    setGuardando(true)
    try {
      let payload
      if (conArchivo) {
        payload = new FormData()
        campos.forEach((c) => {
          const v = valores[c.name]
          if (c.type === 'file') { if (v instanceof File) payload.append(c.name, v) }
          else if (c.type === 'checkbox') payload.append(c.name, v ? 'true' : 'false')
          else if (v !== '' && v !== null && v !== undefined) payload.append(c.name, v)
          else if (editando !== 'nuevo' && ['date', 'number'].includes(c.type)) payload.append(c.name, '') // permite borrar una fecha
        })
        if (editando === 'nuevo') payload.append('empleado', empleadoId)
      } else {
        payload = { ...valores }
        campos.forEach((c) => { if (payload[c.name] === '' && c.type !== 'text') payload[c.name] = null })
        if (editando === 'nuevo') payload.empleado = empleadoId
      }
      if (editando === 'nuevo') await crearRecurso(recurso, payload, conArchivo)
      else await editarRecurso(recurso, editando.id, payload, conArchivo)
      showToast('✅ Guardado', 'exito')
      setEditando(null)
      await cargar()
      onCambio?.()
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo guardar.'), 'error')
    } finally {
      setGuardando(false)
    }
  }

  const eliminar = async (item) => {
    const ok = await confirm({
      titulo: '¿Eliminar este registro?', mensaje: 'Esta acción no se puede deshacer.',
      confirmText: 'Sí, eliminar', cancelText: 'Cancelar', variante: 'peligro',
    })
    if (!ok) return
    try {
      await borrarRecurso(recurso, item.id)
      showToast('Registro eliminado', 'alerta')
      await cargar()
      onCambio?.()
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo eliminar.'), 'error')
    }
  }

  if (editando) {
    return (
      <div className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4">
        <h3 className="font-bold text-text">{editando === 'nuevo' ? (nuevoLabel ?? 'Nuevo registro') : 'Editar registro'}</h3>
        {campos.map((c) => (
          <div key={c.name}>
            {c.type === 'checkbox' ? (
              <label className="flex items-center gap-3 text-base text-text">
                <input type="checkbox" checked={Boolean(valores[c.name])}
                  onChange={(e) => setValores({ ...valores, [c.name]: e.target.checked })} className="h-5 w-5 accent-[#4ade80]" />
                {c.label}
              </label>
            ) : (
              <>
                <label className="mb-1 block text-sm font-medium text-text-secondary">{c.label}{c.required && ' *'}</label>
                {c.type === 'select' ? (
                  <select value={valores[c.name]} onChange={(e) => setValores({ ...valores, [c.name]: e.target.value })} className={inputClass}>
                    <option value="">Selecciona…</option>
                    {c.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </select>
                ) : c.type === 'file' ? (
                  <>
                    <input type="file" accept="image/*,application/pdf"
                      onChange={(e) => setValores({ ...valores, [c.name]: e.target.files?.[0] ?? '' })}
                      className="w-full text-sm text-text-secondary file:mr-3 file:rounded-lg file:border-0 file:bg-accent file:px-4 file:py-3 file:font-semibold file:text-highlight" />
                    {editando !== 'nuevo' && <p className="mt-1 text-xs text-text-secondary">Déjalo vacío para conservar el archivo actual.</p>}
                  </>
                ) : (
                  <input type={c.type} value={valores[c.name] ?? ''} placeholder={c.placeholder} step={c.type === 'number' ? 'any' : undefined}
                    onChange={(e) => setValores({ ...valores, [c.name]: e.target.value })} className={inputClass} />
                )}
              </>
            )}
          </div>
        ))}
        <div className="flex gap-3">
          <button type="button" onClick={guardar} disabled={guardando || faltan} style={{ minHeight: '52px' }} className={`${btnPrimario} flex-1`}>
            {guardando ? 'Guardando…' : 'Guardar'}
          </button>
          <button type="button" onClick={() => setEditando(null)} style={{ minHeight: '52px' }} className={btnSecundario}>Cancelar</button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <button type="button" onClick={() => abrirForm(null)} style={{ minHeight: '52px' }} className={`${btnPrimario} w-full`}>
        + {nuevoLabel ?? titulo}
      </button>
      {cargando && <p className="text-center text-sm text-text-secondary">Cargando…</p>}
      {!cargando && items.length === 0 && <p className="py-6 text-center text-text-secondary">{vacio}</p>}
      {items.map((item) => (
        <div key={item.id} className="flex flex-col gap-2 rounded-xl border border-border bg-card p-4">
          <div className="text-sm text-text">{renderItem(item)}</div>
          <div className="flex flex-wrap gap-2">
            {archivoUrl?.(item) && (
              <button type="button" onClick={() => abrirArchivo(archivoUrl(item)).catch(() => showToast('No se pudo abrir el archivo.', 'error'))}
                className="rounded-lg border border-border px-3 py-2 text-xs text-highlight hover:border-highlight">Ver archivo</button>
            )}
            <button type="button" onClick={() => abrirForm(item)} className="rounded-lg border border-border px-3 py-2 text-xs text-text-secondary hover:border-accent hover:text-text">Editar</button>
            <button type="button" onClick={() => eliminar(item)} className="rounded-lg border border-border px-3 py-2 text-xs text-text-secondary hover:border-error hover:text-error">Eliminar</button>
          </div>
        </div>
      ))}
    </div>
  )
}
