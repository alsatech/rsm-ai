import { useEffect, useState } from 'react'

import { createMovimiento, getGeneradoresInventario } from '../../../api/inventario'
import { getUsuarios, getVehiculos } from '../../../api/flota'
import { useToast } from '../../../hooks/useToast'
import { UNIDAD_LABELS, esProductoCombustible, hoyLocalISO } from '../constants'
import Paso1Producto from './Paso1Producto'
import Paso2Detalle from './Paso2Detalle'
import Paso3Confirmar from './Paso3Confirmar'

const PASOS = [
  { num: 1, titulo: '¿Qué es?' },
  { num: 2, titulo: '¿Cuánto y para qué?' },
  { num: 3, titulo: 'Confirmar' },
]

function estadoInicial(producto) {
  return {
    producto: producto?.id ?? null,
    // Las entradas ya no se registran por aquí — solo llegan vía Adquisiciones
    // (Solicitud → Envío → Recepción → Dar entrada). "+ Movimiento" es solo para salidas.
    tipo: 'salida',
    cantidad: '',
    responsable: '',
    uso_descripcion: '',
    vehiculo: null,           // ID del vehiculo de flota (alternativa a 'generador' en salidas de combustibles)
    generador: null,          // ID del generador de Hidráulica (alternativa a 'vehiculo', ej. Generador Azul)
    vehiculo_codigo: '',      // legacy: el backend lo autollena desde vehiculo o generador
    proyecto_referencia: '',
    notas: '',
    en_resguardo: false,      // true = el material no se usa todo hoy, queda guardado en algún lugar
    resguardo_lugar: '',
    tiempo_comida: '',        // solo alimentos del personal
    retirado_por: null,
    retirado_por_nombre: '',
    fecha_movimiento: hoyLocalISO(), // solo Administración puede cambiarla
  }
}

export default function WizardMovimiento({ productoPreseleccionado, onVolver, onGuardado }) {
  const { showToast } = useToast()
  const [paso, setPaso] = useState(1)
  const [productoSeleccionado, setProductoSeleccionado] = useState(productoPreseleccionado ?? null)
  const [form, setForm] = useState(() => estadoInicial(productoPreseleccionado))
  const [guardando, setGuardando] = useState(false)
  const [confirmacion, setConfirmacion] = useState('') // texto de éxito: muestra la pantalla "listo"
  const [vehiculos, setVehiculos] = useState([])
  const [generadores, setGeneradores] = useState([])
  const [usuarios, setUsuarios] = useState([])

  // Cargamos vehículos y generadores una sola vez al montar — Paso2 y Paso3 los consumen.
  // De vehículos excluimos tipos que no usan combustible propio: trailas, plataformas y
  // remolques. (La lista de flota los trae porque también se usan en checklists, pero en
  // salidas de gasolina/diésel no aplica — son elementos que jalan o transportan, no que
  // carguen.) Los generadores (Chapote, Rancho, Margaritas, Azul) son la otra opción de
  // destino: equipos fijos que también consumen combustible.
  useEffect(() => {
    const TIPOS_SIN_COMBUSTIBLE = new Set(['traila', 'plataforma', 'remolque'])
    getVehiculos()
      .then(({ data }) => setVehiculos(data.filter((v) => !TIPOS_SIN_COMBUSTIBLE.has(v.tipo))))
      .catch(() => setVehiculos([]))
    getGeneradoresInventario().then(({ data }) => setGeneradores(data)).catch(() => setGeneradores([]))
    getUsuarios().then(({ data }) => setUsuarios(data)).catch(() => setUsuarios([]))
  }, [])

  const puedeAvanzar1 = Boolean(productoSeleccionado && form.tipo)
  const cantidadValida = Number(form.cantidad) > 0
  const esCombustible = esProductoCombustible(productoSeleccionado)
  // En salidas de combustible hay que elegir un destino: vehículo o generador.
  const vehiculoObligatorioOk = !esCombustible || Boolean(form.vehiculo || form.generador)
  const resguardoObligatorioOk = !form.en_resguardo || form.resguardo_lugar.trim().length > 0
  const esAlimento = Boolean(productoSeleccionado?.es_alimento_personal)
  const datosDestinoOk = esAlimento
    ? Boolean(form.tiempo_comida && form.retirado_por)
    : vehiculoObligatorioOk && resguardoObligatorioOk
  const puedeAvanzar2 = cantidadValida && datosDestinoOk && Boolean(form.fecha_movimiento)

  const cantidad = Number(form.cantidad) || 0
  const stockActual = Number(productoSeleccionado?.stock_actual) || 0
  const stockResultante = stockActual - cantidad

  const handleGuardar = async () => {
    setGuardando(true)
    try {
      const fd = new FormData()
      fd.append('producto', form.producto)
      fd.append('tipo', form.tipo)
      fd.append('cantidad', form.cantidad)
      if (form.fecha_movimiento !== hoyLocalISO()) fd.append('fecha_movimiento', form.fecha_movimiento)
      if (form.notas) fd.append('notas', form.notas)
      if (esAlimento) {
        fd.append('tiempo_comida', form.tiempo_comida)
        fd.append('retirado_por', form.retirado_por)
      } else {
        if (form.responsable) fd.append('responsable', form.responsable)
        if (form.uso_descripcion) fd.append('uso_descripcion', form.uso_descripcion)
        if (form.vehiculo) fd.append('vehiculo', form.vehiculo)
        if (form.generador) fd.append('generador', form.generador)
        if (form.proyecto_referencia) fd.append('proyecto_referencia', form.proyecto_referencia)
        if (form.en_resguardo) {
          fd.append('en_resguardo', 'true')
          fd.append('resguardo_lugar', form.resguardo_lugar)
        }
      }

      await createMovimiento(fd)

      const unidad = UNIDAD_LABELS[productoSeleccionado?.unidad_medida]
      const texto = `${productoSeleccionado.descripcion} — Stock actual: ${stockResultante} ${unidad}`
      showToast(`✅ Salida registrada — Stock actual: ${stockResultante} ${unidad}`, 'exito')
      setConfirmacion(texto)
      onGuardado?.()
    } catch (err) {
      const mensaje = Object.values(err?.response?.data ?? {})[0]?.[0] || 'No se pudo registrar el movimiento.'
      showToast(mensaje, 'error')
    } finally {
      setGuardando(false)
    }
  }

  const otraSalida = () => {
    setProductoSeleccionado(null)
    setForm(estadoInicial(null))
    setConfirmacion('')
    setPaso(1)
  }

  if (confirmacion) {
    return (
      <div className="min-h-svh bg-bg px-4 py-10">
        <div className="mx-auto max-w-md rounded-2xl border border-border bg-card p-5 text-center">
          <p className="mb-2 text-5xl">✅</p>
          <p className="mb-2 text-2xl font-bold text-text">Salida registrada</p>
          <p className="mb-6 text-sm text-text-secondary">{confirmacion}</p>
          <div className="flex flex-col gap-3">
            <button
              type="button"
              onClick={otraSalida}
              style={{ minHeight: '64px' }}
              className="w-full rounded-2xl bg-accent text-lg font-bold text-highlight transition active:scale-95"
            >
              ➕ Registrar otra salida
            </button>
            <button
              type="button"
              onClick={onVolver}
              style={{ minHeight: '56px' }}
              className="w-full rounded-xl border border-border text-base text-text-secondary transition hover:border-text-secondary hover:text-text"
            >
              Terminar
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-svh bg-bg pb-10">
      <header className="sticky top-0 z-10 border-b border-border bg-bg px-4 py-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onVolver}
            className="flex h-10 w-10 items-center justify-center rounded-full border border-border text-text-secondary hover:border-accent hover:text-text"
          >
            ←
          </button>
          <div>
            <h1 className="font-bold text-highlight">Nuevo movimiento</h1>
            <p className="text-xs text-text-secondary">Paso {paso} de 3 — {PASOS[paso - 1].titulo}</p>
          </div>
        </div>

        <div className="mt-3 flex gap-1.5">
          {PASOS.map((p) => (
            <div key={p.num} className={`h-1.5 flex-1 rounded-full ${paso >= p.num ? 'bg-highlight' : 'bg-border'}`} />
          ))}
        </div>
      </header>

      <div className="px-4 py-5">
        {paso === 1 && (
          <Paso1Producto
            form={form}
            setForm={setForm}
            productoSeleccionado={productoSeleccionado}
            setProductoSeleccionado={setProductoSeleccionado}
          />
        )}
        {paso === 2 && (
          <Paso2Detalle
            form={form}
            setForm={setForm}
            productoSeleccionado={productoSeleccionado}
            vehiculos={vehiculos}
            generadores={generadores}
            usuarios={usuarios}
          />
        )}
        {paso === 3 && (
          <Paso3Confirmar
            form={form}
            productoSeleccionado={productoSeleccionado}
            stockResultante={stockResultante}
            guardando={guardando}
            onGuardar={handleGuardar}
            vehiculos={vehiculos}
            generadores={generadores}
          />
        )}

        {paso < 3 && (
          <div className="mt-6 flex gap-3">
            {paso > 1 && (
              <button
                type="button"
                onClick={() => setPaso((p) => p - 1)}
                style={{ minHeight: '56px' }}
                className="flex-1 rounded-xl border border-border text-base text-text-secondary transition hover:border-text-secondary hover:text-text"
              >
                ← Anterior
              </button>
            )}
            <button
              type="button"
              onClick={() => setPaso((p) => p + 1)}
              disabled={(paso === 1 && !puedeAvanzar1) || (paso === 2 && !puedeAvanzar2)}
              style={{ minHeight: '56px' }}
              className="flex-1 rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Siguiente →
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
