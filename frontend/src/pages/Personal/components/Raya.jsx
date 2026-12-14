import { useCallback, useEffect, useState } from 'react'

import {
  createRaya, createRayaLinea, deleteRaya, deleteRayaLinea, descargarRayaExcel, getEmpleados, getRaya, getRayas, mensajeError,
  pagarRaya, reabrirRaya, updateRayaLinea,
} from '../../../api/personal'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import { btnPrimario, btnSecundario, formatFecha, formatMoneda, inputClass } from '../constants'

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
function semanaActual() {
  const hoy = new Date()
  const lunes = new Date(hoy); lunes.setDate(hoy.getDate() - ((hoy.getDay() + 6) % 7))
  const domingo = new Date(lunes); domingo.setDate(lunes.getDate() + 6)
  return [iso(lunes), iso(domingo)]
}
const num = (v) => Number(v) || 0

function Linea({ l, editable, onGuardar, onQuitar }) {
  const [v, setV] = useState({ sueldo_base: l.sueldo_base, extras: l.extras, bonos: l.bonos, deducciones: l.deducciones, descuento_prestamo: l.descuento_prestamo, prestamo: l.prestamo ?? '', notas: l.notas })
  useEffect(() => { setV({ sueldo_base: l.sueldo_base, extras: l.extras, bonos: l.bonos, deducciones: l.deducciones, descuento_prestamo: l.descuento_prestamo, prestamo: l.prestamo ?? '', notas: l.notas }) }, [l])
  const neto = num(v.sueldo_base) + num(v.extras) + num(v.bonos) - num(v.deducciones) - num(v.descuento_prestamo)
  const guardar = (patch) => onGuardar(l.id, { ...v, ...patch, prestamo: (patch?.prestamo ?? v.prestamo) || null })
  const campo = (n, label) => (
    <div>
      <label className="mb-1 block text-xs text-text-secondary">{label}</label>
      <input type="number" step="any" min="0" disabled={!editable} value={v[n]} onChange={(e) => setV({ ...v, [n]: e.target.value })} onBlur={() => guardar()} className={`${inputClass} !py-2`} />
    </div>
  )
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <p className="font-semibold text-text">{l.empleado_nombre}</p>
        <p className={`font-mono text-lg font-bold ${neto < 0 ? 'text-error' : 'text-highlight'}`}>{formatMoneda(neto)}</p>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {campo('sueldo_base', 'Sueldo base')}{campo('extras', 'Extras')}{campo('bonos', 'Bonos')}{campo('deducciones', 'Deducciones')}
      </div>
      {(l.prestamos_activos.length > 0 || num(v.descuento_prestamo) > 0) && (
        <div className="mt-3 grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs text-text-secondary">Préstamo</label>
            <select disabled={!editable} value={v.prestamo} onChange={(e) => { setV({ ...v, prestamo: e.target.value }); guardar({ prestamo: e.target.value }) }} className={`${inputClass} !py-2`}>
              <option value="">—</option>
              {l.prestamos_activos.map((p) => <option key={p.id} value={p.id}>Saldo {formatMoneda(p.saldo)}{p.motivo && ` · ${p.motivo}`}</option>)}
            </select>
          </div>
          {campo('descuento_prestamo', 'Descuento préstamo')}
        </div>
      )}
      <div className="mt-3 flex items-center gap-2">
        <input type="text" disabled={!editable} placeholder="Notas (faltas, horas extra…)" value={v.notas} onChange={(e) => setV({ ...v, notas: e.target.value })} onBlur={() => guardar()} className={`${inputClass} !py-2 text-sm`} />
        {editable && <button type="button" onClick={() => onQuitar(l)} className="shrink-0 text-xs text-text-secondary hover:text-error">Quitar</button>}
      </div>
    </div>
  )
}

function DetalleRaya({ id, onVolver, onCambio }) {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [raya, setRaya] = useState(null)
  const [faltantes, setFaltantes] = useState([])
  const cargar = useCallback(async () => { const { data } = await getRaya(id); setRaya(data) }, [id])
  useEffect(() => { cargar() }, [cargar])
  useEffect(() => {
    if (raya?.estatus === 'borrador') {
      getEmpleados({ estatus: 'activo' }).then(({ data }) => setFaltantes(data.filter((e) => !raya.lineas.some((l) => l.empleado === e.id))))
    }
  }, [raya])

  if (!raya) return <p className="text-center text-sm text-text-secondary">Cargando…</p>
  const editable = raya.estatus === 'borrador'
  const accion = async (fn, ok) => { try { await fn(); if (ok) showToast(ok, 'exito'); await cargar(); onCambio?.() } catch (err) { showToast(mensajeError(err, 'No se pudo completar la acción.'), 'error') } }

  const guardarLinea = async (lid, data) => {
    try { await updateRayaLinea(lid, data); await cargar() } catch (err) { showToast(mensajeError(err, 'No se pudo guardar la línea.'), 'error'); await cargar() }
  }
  const quitar = async (l) => { if (await confirm({ titulo: `¿Quitar a ${l.empleado_nombre} de esta raya?`, confirmText: 'Sí, quitar', cancelText: 'No', variante: 'peligro' })) accion(() => deleteRayaLinea(l.id)) }
  const pagar = async () => {
    const si = await confirm({ titulo: '¿Marcar la raya como pagada?', mensaje: `Total ${formatMoneda(raya.total)}. Se registrarán los descuentos de préstamos como abonos.`, confirmText: 'Sí, pagada', cancelText: 'Todavía no' })
    if (si) accion(() => pagarRaya(raya.id, iso(new Date())), '✅ Raya pagada')
  }
  const reabrir = async () => {
    const si = await confirm({ titulo: '¿Reabrir la raya?', mensaje: 'Se revierten los abonos a préstamos que generó.', confirmText: 'Sí, reabrir', cancelText: 'No', variante: 'peligro' })
    if (si) accion(() => reabrirRaya(raya.id), 'Raya reabierta')
  }
  const eliminar = async () => {
    const si = await confirm({ titulo: '¿Eliminar esta raya?', confirmText: 'Sí, eliminar', cancelText: 'No', variante: 'peligro' })
    if (si) { try { await deleteRaya(raya.id); onCambio?.(); onVolver() } catch (err) { showToast(mensajeError(err, 'No se pudo eliminar.'), 'error') } }
  }

  return (
    <div className="flex flex-col gap-4">
      <button type="button" onClick={onVolver} className="self-start text-sm text-text-secondary hover:text-text">← Rayas</button>
      <div className="rounded-2xl border border-border bg-card p-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="font-bold text-text">Semana {formatFecha(raya.fecha_inicio)} → {formatFecha(raya.fecha_fin)}</h2>
            <p className="text-sm text-text-secondary">{raya.num_empleados} empleado(s){raya.fecha_pago && ` · pagada el ${formatFecha(raya.fecha_pago)}`}</p>
          </div>
          <span className={`rounded-full border px-3 py-1 text-xs ${editable ? 'border-yellow-400 text-yellow-400' : 'border-highlight text-highlight'}`}>{raya.estatus_display}</span>
        </div>
        <p className="mt-2 font-mono text-2xl font-bold text-highlight">{formatMoneda(raya.total)}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {editable ? <button type="button" onClick={pagar} style={{ minHeight: '48px' }} className={btnPrimario}>✔ Marcar como pagada</button>
            : <button type="button" onClick={reabrir} className={`${btnSecundario} py-2 text-sm`}>Reabrir</button>}
          <button type="button" onClick={() => descargarRayaExcel(raya.id, raya.fecha_inicio).catch(() => showToast('No se pudo exportar.', 'error'))} className={`${btnSecundario} py-2 text-sm`}>📥 Excel</button>
          {editable && <button type="button" onClick={eliminar} className={`${btnSecundario} py-2 text-sm hover:!border-error hover:!text-error`}>Eliminar</button>}
        </div>
      </div>
      {raya.lineas.map((l) => <Linea key={l.id} l={l} editable={editable} onGuardar={guardarLinea} onQuitar={quitar} />)}
      {editable && faltantes.length > 0 && (
        <select value="" onChange={(e) => e.target.value && accion(() => createRayaLinea({ raya: raya.id, empleado: e.target.value }))} className={inputClass}>
          <option value="">+ Agregar empleado a la raya…</option>
          {faltantes.map((e) => <option key={e.id} value={e.id}>{e.nombre}</option>)}
        </select>
      )}
    </div>
  )
}

export default function Raya({ onCambio }) {
  const { showToast } = useToast()
  const [rayas, setRayas] = useState([])
  const [cargando, setCargando] = useState(true)
  const [abierta, setAbierta] = useState(null)
  const [nueva, setNueva] = useState(false)
  const [[ini, fin], setRango] = useState(semanaActual())
  const [creando, setCreando] = useState(false)

  const cargar = useCallback(async () => { setCargando(true); try { const { data } = await getRayas(); setRayas(data) } finally { setCargando(false) } }, [])
  useEffect(() => { cargar() }, [cargar])

  const crear = async () => {
    setCreando(true)
    try {
      const { data } = await createRaya({ fecha_inicio: ini, fecha_fin: fin })
      showToast('✅ Raya creada con los empleados activos', 'exito')
      setNueva(false); await cargar(); setAbierta(data.id)
    } catch (err) { showToast(mensajeError(err, 'No se pudo crear la raya.'), 'error') } finally { setCreando(false) }
  }

  if (abierta) return <DetalleRaya id={abierta} onVolver={() => { setAbierta(null); cargar() }} onCambio={() => { cargar(); onCambio?.() }} />

  return (
    <div className="flex flex-col gap-3">
      {nueva ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
          <h3 className="font-bold text-text">Nueva raya semanal</h3>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="mb-1 block text-sm text-text-secondary">Del</label><input type="date" value={ini} onChange={(e) => setRango([e.target.value, fin])} className={inputClass} /></div>
            <div><label className="mb-1 block text-sm text-text-secondary">Al</label><input type="date" value={fin} min={ini} onChange={(e) => setRango([ini, e.target.value])} className={inputClass} /></div>
          </div>
          <p className="text-xs text-text-secondary">Se crea con todos los empleados activos, su sueldo semanal y el descuento de su préstamo activo. Podrás ajustar todo antes de pagar.</p>
          <div className="flex gap-3">
            <button type="button" onClick={crear} disabled={creando || !ini || !fin} style={{ minHeight: '52px' }} className={`${btnPrimario} flex-1`}>{creando ? 'Creando…' : 'Crear raya'}</button>
            <button type="button" onClick={() => setNueva(false)} style={{ minHeight: '52px' }} className={btnSecundario}>Cancelar</button>
          </div>
        </div>
      ) : <button type="button" onClick={() => setNueva(true)} style={{ minHeight: '52px' }} className={`${btnPrimario} w-full`}>+ Nueva raya semanal</button>}
      {cargando && <p className="text-center text-sm text-text-secondary">Cargando…</p>}
      {!cargando && rayas.length === 0 && <p className="py-6 text-center text-text-secondary">Aún no hay rayas. Captura el sueldo semanal en cada expediente y crea la primera.</p>}
      {rayas.map((r) => (
        <button key={r.id} type="button" onClick={() => setAbierta(r.id)} className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card p-4 text-left transition hover:border-highlight">
          <div>
            <p className="font-semibold text-text">{formatFecha(r.fecha_inicio)} → {formatFecha(r.fecha_fin)}</p>
            <p className="text-xs text-text-secondary">{r.num_empleados} empleado(s)</p>
          </div>
          <div className="text-right">
            <p className="font-mono font-bold text-highlight">{formatMoneda(r.total)}</p>
            <span className={`text-xs ${r.estatus === 'pagada' ? 'text-highlight' : 'text-yellow-400'}`}>{r.estatus_display}</span>
          </div>
        </button>
      ))}
    </div>
  )
}
