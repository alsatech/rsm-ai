import { useCallback, useEffect, useState } from 'react'

import { descargarPlantillaExcel, getEmpleados } from '../../../api/personal'
import { useToast } from '../../../hooks/useToast'
import { btnPrimario, btnSecundario, formatFecha, formatMoneda, inputClass } from '../constants'
import FichaEmpleado from './FichaEmpleado'
import FormularioEmpleado from './FormularioEmpleado'

export default function ListaEmpleados({ onCambio, empleadoInicial }) {
  const { showToast } = useToast()
  const [empleados, setEmpleados] = useState([])
  const [cargando, setCargando] = useState(true)
  const [busqueda, setBusqueda] = useState('')
  const [estatus, setEstatus] = useState('activo')
  const [seleccionado, setSeleccionado] = useState(empleadoInicial ?? null)
  const [nuevo, setNuevo] = useState(false)

  const cargar = useCallback(async () => {
    setCargando(true)
    try {
      const { data } = await getEmpleados({ q: busqueda || undefined, estatus: estatus || undefined })
      setEmpleados(data)
    } finally { setCargando(false) }
  }, [busqueda, estatus])
  useEffect(() => { const t = setTimeout(cargar, 250); return () => clearTimeout(t) }, [cargar])

  const refrescar = () => { cargar(); onCambio?.() }

  if (nuevo) return <FormularioEmpleado onCancelar={() => setNuevo(false)} onGuardado={(e) => { setNuevo(false); refrescar(); setSeleccionado(e.id) }} />
  if (seleccionado) return <FichaEmpleado empleadoId={seleccionado} onVolver={() => { setSeleccionado(null); cargar() }} onCambio={refrescar} />

  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-3">
        <button type="button" onClick={() => setNuevo(true)} style={{ minHeight: '56px' }} className={`${btnPrimario} flex-1`}>+ Nuevo empleado</button>
        <button type="button" style={{ minHeight: '56px' }} className={btnSecundario}
          onClick={() => descargarPlantillaExcel(estatus || undefined).catch(() => showToast('No se pudo exportar.', 'error'))}>📥 Excel</button>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <input type="text" value={busqueda} onChange={(e) => setBusqueda(e.target.value)} placeholder="Buscar por nombre, puesto o área…" className={inputClass} />
        <select value={estatus} onChange={(e) => setEstatus(e.target.value)} className={inputClass}>
          <option value="activo">Activos</option><option value="baja">Bajas</option><option value="">Todos</option>
        </select>
      </div>
      {cargando && <p className="text-center text-sm text-text-secondary">Cargando plantilla…</p>}
      {!cargando && empleados.length === 0 && <p className="py-8 text-center text-text-secondary">No hay empleados con ese filtro.</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {empleados.map((e) => (
          <button key={e.id} type="button" onClick={() => setSeleccionado(e.id)}
            className="rounded-2xl border border-border bg-card p-4 text-left transition hover:border-highlight">
            <div className="flex items-start justify-between gap-2">
              <p className="font-bold text-text">{e.nombre}</p>
              {e.estatus === 'baja' && <span className="rounded-full border border-error px-2 py-0.5 text-xs text-error">Baja</span>}
            </div>
            <p className="text-sm text-text-secondary">{[e.puesto, e.area].filter(Boolean).join(' · ') || 'Sin puesto asignado'}</p>
            <p className="mt-2 text-xs text-text-secondary">
              {e.fecha_ingreso ? `Ingreso ${formatFecha(e.fecha_ingreso)}` : 'Sin fecha de ingreso'}{e.telefono && ` · 📞 ${e.telefono}`}
            </p>
            {Number(e.saldo_prestamos) > 0 && <p className="mt-1 text-xs text-highlight">Préstamo pendiente: {formatMoneda(e.saldo_prestamos)}</p>}
          </button>
        ))}
      </div>
      {!cargando && <p className="text-center text-xs text-text-secondary">{empleados.length} empleado(s)</p>}
    </div>
  )
}
