import { useCallback, useEffect, useState } from 'react'

import { cancelarPrestamo, createAbono, createPrestamo, deleteAbono, getPrestamos, mensajeError } from '../../../api/personal'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import { ESTATUS_PRESTAMO_CLASE, btnPrimario, btnSecundario, formatFecha, formatMoneda, inputClass } from '../constants'

const hoyISO = () => new Date().toISOString().slice(0, 10)

function FormularioPrestamo({ empleadoId, onCancelar, onGuardado }) {
  const { showToast } = useToast()
  const [v, setV] = useState({ fecha: hoyISO(), monto: '', descuento_semanal: '', motivo: '', notas: '' })
  const [guardando, setGuardando] = useState(false)
  const ok = Number(v.monto) > 0 && Number(v.descuento_semanal) > 0

  const guardar = async () => {
    setGuardando(true)
    try {
      await createPrestamo({ ...v, empleado: empleadoId })
      showToast('✅ Préstamo registrado', 'exito')
      onGuardado()
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo registrar el préstamo.'), 'error')
    } finally { setGuardando(false) }
  }
  const campo = (n, l, t = 'text') => (
    <div>
      <label className="mb-1 block text-sm font-medium text-text-secondary">{l}</label>
      <input type={t} value={v[n]} onChange={(e) => setV({ ...v, [n]: e.target.value })} className={inputClass} />
    </div>
  )
  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4">
      <h3 className="font-bold text-text">Nuevo préstamo</h3>
      {campo('fecha', 'Fecha *', 'date')}
      {campo('monto', 'Monto del préstamo ($) *', 'number')}
      {campo('descuento_semanal', 'Descuento semanal ($) *', 'number')}
      {ok && Number(v.descuento_semanal) <= Number(v.monto) && (
        <p className="text-sm text-text-secondary">≈ {Math.ceil(Number(v.monto) / Number(v.descuento_semanal))} semanas para liquidarlo</p>
      )}
      {campo('motivo', 'Motivo')}
      {campo('notas', 'Notas')}
      <div className="flex gap-3">
        <button type="button" onClick={guardar} disabled={guardando || !ok} style={{ minHeight: '52px' }} className={`${btnPrimario} flex-1`}>{guardando ? 'Guardando…' : 'Registrar préstamo'}</button>
        <button type="button" onClick={onCancelar} style={{ minHeight: '52px' }} className={btnSecundario}>Cancelar</button>
      </div>
    </div>
  )
}

function TarjetaPrestamo({ p, onCambio }) {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [abierto, setAbierto] = useState(false)
  const [monto, setMonto] = useState(p.descuento_semanal)
  const [tipo, setTipo] = useState('descuento')
  const [enviando, setEnviando] = useState(false)

  const abonar = async () => {
    setEnviando(true)
    try {
      await createAbono({ prestamo: p.id, fecha: hoyISO(), monto, tipo })
      showToast('✅ Abono registrado', 'exito')
      onCambio()
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo registrar el abono.'), 'error')
    } finally { setEnviando(false) }
  }
  const quitarAbono = async (a) => {
    const si = await confirm({ titulo: '¿Eliminar este abono?', mensaje: `${formatFecha(a.fecha)} — ${formatMoneda(a.monto)}`, confirmText: 'Sí, eliminar', cancelText: 'Cancelar', variante: 'peligro' })
    if (!si) return
    try { await deleteAbono(a.id); onCambio() } catch (err) { showToast(mensajeError(err, 'No se pudo eliminar.'), 'error') }
  }
  const cancelar = async () => {
    const si = await confirm({ titulo: '¿Cancelar este préstamo?', mensaje: 'Dejará de aparecer en los descuentos de la semana.', confirmText: 'Sí, cancelar', cancelText: 'No', variante: 'peligro' })
    if (!si) return
    try { await cancelarPrestamo(p.id); onCambio() } catch (err) { showToast(mensajeError(err, 'No se pudo cancelar.'), 'error') }
  }

  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <button type="button" onClick={() => setAbierto(!abierto)} className="flex w-full items-start justify-between gap-3 text-left">
        <div>
          {p.empleado_nombre && <p className="font-semibold text-text">{p.empleado_nombre}</p>}
          <p className="text-sm text-text-secondary">{formatFecha(p.fecha)} · {p.motivo || 'Sin motivo'}</p>
          <p className="mt-1 text-sm text-text">Préstamo {formatMoneda(p.monto)} · descuento {formatMoneda(p.descuento_semanal)}/semana</p>
        </div>
        <div className="text-right">
          <span className={`rounded-full border px-2 py-0.5 text-xs ${ESTATUS_PRESTAMO_CLASE[p.estatus]}`}>{p.estatus_display}</span>
          <p className="mt-1 font-mono font-bold text-highlight">{formatMoneda(p.saldo)}</p>
          <p className="text-xs text-text-secondary">saldo</p>
        </div>
      </button>
      {abierto && (
        <div className="mt-3 flex flex-col gap-3 border-t border-border pt-3">
          {p.estatus === 'activo' && (
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[110px] flex-1">
                <label className="mb-1 block text-xs text-text-secondary">Monto a abonar</label>
                <input type="number" step="any" value={monto} onChange={(e) => setMonto(e.target.value)} className={inputClass} />
              </div>
              <select value={tipo} onChange={(e) => setTipo(e.target.value)} className={`${inputClass} !w-auto`}>
                <option value="descuento">Descuento semanal</option><option value="extra">Abono extra</option>
              </select>
              <button type="button" onClick={abonar} disabled={enviando || !(Number(monto) > 0)} style={{ minHeight: '48px' }} className={btnPrimario}>Abonar</button>
            </div>
          )}
          {p.abonos.length === 0 ? <p className="text-sm text-text-secondary">Sin abonos todavía.</p> : (
            <ul className="flex flex-col gap-1 text-sm">
              {p.abonos.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-2 text-text">
                  <span>{formatFecha(a.fecha)} · {a.tipo_display}</span>
                  <span className="flex items-center gap-3 font-mono">{formatMoneda(a.monto)}
                    <button type="button" onClick={() => quitarAbono(a)} className="text-xs text-text-secondary hover:text-error">✕</button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {p.estatus === 'activo' && <button type="button" onClick={cancelar} className="self-start text-xs text-text-secondary underline hover:text-error">Cancelar préstamo</button>}
        </div>
      )}
    </div>
  )
}

/** Préstamos de un empleado (con alta) o, sin empleadoId, de todos (consulta). */
export default function PrestamosEmpleado({ empleadoId, empleadoActivo = true, onCambio }) {
  const [prestamos, setPrestamos] = useState([])
  const [cargando, setCargando] = useState(true)
  const [nuevo, setNuevo] = useState(false)
  const [estatus, setEstatus] = useState(empleadoId ? '' : 'activo')

  const cargar = useCallback(async () => {
    setCargando(true)
    try {
      const { data } = await getPrestamos({ empleado: empleadoId, estatus: estatus || undefined })
      setPrestamos(data)
    } finally { setCargando(false) }
  }, [empleadoId, estatus])
  useEffect(() => { cargar() }, [cargar])

  const refrescar = () => { cargar(); onCambio?.() }

  if (nuevo) return <FormularioPrestamo empleadoId={empleadoId} onCancelar={() => setNuevo(false)} onGuardado={() => { setNuevo(false); refrescar() }} />

  return (
    <div className="flex flex-col gap-3">
      {empleadoId && empleadoActivo && (
        <button type="button" onClick={() => setNuevo(true)} style={{ minHeight: '52px' }} className={`${btnPrimario} w-full`}>+ Nuevo préstamo</button>
      )}
      <select value={estatus} onChange={(e) => setEstatus(e.target.value)} className={inputClass}>
        <option value="">Todos</option><option value="activo">Activos</option><option value="liquidado">Liquidados</option><option value="cancelado">Cancelados</option>
      </select>
      {cargando && <p className="text-center text-sm text-text-secondary">Cargando…</p>}
      {!cargando && prestamos.length === 0 && <p className="py-6 text-center text-text-secondary">No hay préstamos{estatus ? ' con ese estatus' : ''}.</p>}
      {prestamos.map((p) => <TarjetaPrestamo key={p.id} p={p} onCambio={refrescar} />)}
    </div>
  )
}
