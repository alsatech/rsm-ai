import { useCallback, useEffect, useState } from 'react'

import {
  aprobarVacaciones, cancelarVacaciones, createSolicitudVacaciones, getCalendarioVacaciones, getEmpleados, getSaldosVacaciones,
  getSolicitudesVacaciones, mensajeError, rechazarVacaciones,
} from '../../../api/personal'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import { btnPrimario, btnSecundario, formatFecha, inputClass } from '../constants'

const BADGE = {
  pendiente: 'border-yellow-400 text-yellow-400', aprobada: 'border-highlight text-highlight',
  rechazada: 'border-error text-error', cancelada: 'border-border text-text-secondary',
}

function diasEntre(a, b) {
  if (!a || !b) return ''
  const n = Math.round((new Date(`${b}T00:00:00`) - new Date(`${a}T00:00:00`)) / 86400000) + 1
  return n > 0 ? n : ''
}

function FormularioSolicitud({ empleadoId, onCancelar, onGuardada }) {
  const { showToast } = useToast()
  const [empleados, setEmpleados] = useState([])
  const [v, setV] = useState({ empleado: empleadoId ?? '', fecha_inicio: '', fecha_fin: '', dias: '', notas: '', aprobar: true })
  const [guardando, setGuardando] = useState(false)
  useEffect(() => { if (!empleadoId) getEmpleados({ estatus: 'activo' }).then(({ data }) => setEmpleados(data)) }, [empleadoId])

  const set = (patch) => setV((p) => {
    const n = { ...p, ...patch }
    if ('fecha_inicio' in patch || 'fecha_fin' in patch) n.dias = diasEntre(n.fecha_inicio, n.fecha_fin)
    return n
  })
  const ok = v.empleado && v.fecha_inicio && v.fecha_fin && Number(v.dias) > 0

  const guardar = async () => {
    setGuardando(true)
    try {
      await createSolicitudVacaciones(v)
      showToast(v.aprobar ? '✅ Vacaciones registradas y aprobadas' : '✅ Solicitud registrada', 'exito')
      onGuardada()
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo registrar.'), 'error')
    } finally { setGuardando(false) }
  }

  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4">
      <h3 className="font-bold text-text">Nueva solicitud de vacaciones</h3>
      {!empleadoId && (
        <div>
          <label className="mb-1 block text-sm text-text-secondary">Empleado *</label>
          <select value={v.empleado} onChange={(e) => set({ empleado: e.target.value })} className={inputClass}>
            <option value="">Selecciona…</option>
            {empleados.map((e) => <option key={e.id} value={e.id}>{e.nombre}</option>)}
          </select>
        </div>
      )}
      <div className="grid grid-cols-2 gap-3">
        <div><label className="mb-1 block text-sm text-text-secondary">Del *</label><input type="date" value={v.fecha_inicio} onChange={(e) => set({ fecha_inicio: e.target.value })} className={inputClass} /></div>
        <div><label className="mb-1 block text-sm text-text-secondary">Al *</label><input type="date" value={v.fecha_fin} min={v.fecha_inicio} onChange={(e) => set({ fecha_fin: e.target.value })} className={inputClass} /></div>
      </div>
      <div>
        <label className="mb-1 block text-sm text-text-secondary">Días de vacaciones a descontar *</label>
        <input type="number" step="0.5" value={v.dias} onChange={(e) => setV({ ...v, dias: e.target.value })} className={inputClass} />
        <p className="mt-1 text-xs text-text-secondary">Se calcula con el rango; ajústalo si no cuentan domingos u otros días de descanso.</p>
      </div>
      <div><label className="mb-1 block text-sm text-text-secondary">Notas</label><input type="text" value={v.notas} onChange={(e) => setV({ ...v, notas: e.target.value })} className={inputClass} /></div>
      <label className="flex items-center gap-3 text-base text-text">
        <input type="checkbox" checked={v.aprobar} onChange={(e) => setV({ ...v, aprobar: e.target.checked })} className="h-5 w-5 accent-[#4ade80]" />
        Aprobar de una vez
      </label>
      <div className="flex gap-3">
        <button type="button" onClick={guardar} disabled={guardando || !ok} style={{ minHeight: '52px' }} className={`${btnPrimario} flex-1`}>{guardando ? 'Guardando…' : 'Registrar'}</button>
        <button type="button" onClick={onCancelar} style={{ minHeight: '52px' }} className={btnSecundario}>Cancelar</button>
      </div>
    </div>
  )
}

function Tarjeta({ s, onCambio }) {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const correr = async (fn, okMsg) => {
    try { await fn(); if (okMsg) showToast(okMsg, 'exito'); onCambio() } catch (err) { showToast(mensajeError(err, 'No se pudo completar la acción.'), 'error') }
  }
  const rechazar = () => {
    const motivo = window.prompt('Motivo del rechazo (opcional):')
    if (motivo === null) return
    correr(() => rechazarVacaciones(s.id, motivo), 'Solicitud rechazada')
  }
  const cancelar = async () => {
    const si = await confirm({ titulo: '¿Cancelar estas vacaciones?', mensaje: s.estatus === 'aprobada' ? 'Los días regresan al saldo del empleado.' : '', confirmText: 'Sí, cancelar', cancelText: 'No', variante: 'peligro' })
    if (si) correr(() => cancelarVacaciones(s.id), 'Vacaciones canceladas')
  }
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-border bg-card p-4 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-semibold text-text">{s.empleado_nombre}</p>
          <p className="text-text-secondary">{formatFecha(s.fecha_inicio)} → {formatFecha(s.fecha_fin)} · {Number(s.dias)} día(s)</p>
          {s.notas && <p className="text-text">{s.notas}</p>}
          {s.motivo_rechazo && <p className="text-error">Rechazo: {s.motivo_rechazo}</p>}
        </div>
        <span className={`shrink-0 rounded-full border px-2 py-0.5 text-xs ${BADGE[s.estatus]}`}>{s.estatus_display}</span>
      </div>
      <div className="flex flex-wrap gap-2">
        {s.estatus === 'pendiente' && <>
          <button type="button" onClick={() => correr(() => aprobarVacaciones(s.id), '✅ Vacaciones aprobadas')} className="rounded-lg bg-accent px-4 py-2 text-xs font-bold text-highlight">Aprobar</button>
          <button type="button" onClick={rechazar} className="rounded-lg border border-border px-3 py-2 text-xs text-text-secondary hover:border-error hover:text-error">Rechazar</button>
        </>}
        {['pendiente', 'aprobada'].includes(s.estatus) && <button type="button" onClick={cancelar} className="rounded-lg border border-border px-3 py-2 text-xs text-text-secondary hover:border-error hover:text-error">Cancelar</button>}
      </div>
    </div>
  )
}

/** Con empleadoId: solicitudes de ese empleado. Sin él: vista global (pendientes, saldos, calendario, historial). */
export default function Vacaciones({ empleadoId, onCambio }) {
  const [solicitudes, setSolicitudes] = useState([])
  const [saldos, setSaldos] = useState([])
  const [calendario, setCalendario] = useState([])
  const [nueva, setNueva] = useState(false)
  const [cargando, setCargando] = useState(true)

  const cargar = useCallback(async () => {
    setCargando(true)
    try {
      const [s, sa, c] = await Promise.all([
        getSolicitudesVacaciones({ empleado: empleadoId }),
        empleadoId ? Promise.resolve({ data: [] }) : getSaldosVacaciones(),
        empleadoId ? Promise.resolve({ data: [] }) : getCalendarioVacaciones(),
      ])
      setSolicitudes(s.data); setSaldos(sa.data); setCalendario(c.data)
    } finally { setCargando(false) }
  }, [empleadoId])
  useEffect(() => { cargar() }, [cargar])

  const refrescar = () => { cargar(); onCambio?.() }

  if (nueva) return <FormularioSolicitud empleadoId={empleadoId} onCancelar={() => setNueva(false)} onGuardada={() => { setNueva(false); refrescar() }} />

  const pendientes = solicitudes.filter((s) => s.estatus === 'pendiente')
  const historial = solicitudes.filter((s) => s.estatus !== 'pendiente')
  return (
    <div className="flex flex-col gap-4">
      <button type="button" onClick={() => setNueva(true)} style={{ minHeight: '52px' }} className={`${btnPrimario} w-full`}>+ Solicitar / registrar vacaciones</button>
      {cargando && <p className="text-center text-sm text-text-secondary">Cargando…</p>}

      {pendientes.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="font-bold text-yellow-400">⏳ Pendientes de aprobar ({pendientes.length})</h3>
          {pendientes.map((s) => <Tarjeta key={s.id} s={s} onCambio={refrescar} />)}
        </section>
      )}

      {!empleadoId && (
        <>
          <section className="rounded-2xl border border-border bg-card p-4">
            <h3 className="mb-2 font-bold text-text">🗓️ Quién está fuera (próximos 90 días)</h3>
            {calendario.length === 0 ? <p className="text-sm text-text-secondary">Nadie tiene vacaciones aprobadas próximamente.</p> : (
              <ul className="flex flex-col gap-1 text-sm">
                {calendario.map((c) => <li key={c.id} className="flex justify-between gap-2 text-text"><span>{c.empleado_nombre}</span><span className="text-text-secondary">{formatFecha(c.fecha_inicio)} → {formatFecha(c.fecha_fin)}</span></li>)}
              </ul>
            )}
          </section>
          <section className="rounded-2xl border border-border bg-card p-4">
            <h3 className="mb-2 font-bold text-text">Saldo por empleado</h3>
            <ul className="flex flex-col gap-2 text-sm">
              {saldos.map((s) => (
                <li key={s.empleado} className="flex items-center justify-between gap-2">
                  <span className="text-text">{s.empleado_nombre}</span>
                  {!s.resumen ? <span className="text-xs text-text-secondary">sin fecha de ingreso</span>
                    : !s.resumen.derecho ? <span className="text-xs text-text-secondary">aún no cumple 1 año</span>
                      : <span className="font-mono text-text-secondary"><b className="text-highlight">{Number(s.resumen.disponibles)}</b> de {s.resumen.derecho} días{Number(s.pendientes) > 0 && ` · ${Number(s.pendientes)} pend.`}</span>}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="flex flex-col gap-2">
        <h3 className="font-bold text-text">Historial</h3>
        {historial.length === 0 && !cargando && <p className="py-4 text-center text-text-secondary">Sin solicitudes registradas.</p>}
        {historial.map((s) => <Tarjeta key={s.id} s={s} onCambio={refrescar} />)}
      </section>
    </div>
  )
}
