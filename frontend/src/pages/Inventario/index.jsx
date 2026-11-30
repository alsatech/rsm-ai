import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import RecepcionMaterialCampo from './components/Adquisiciones/RecepcionMaterialCampo'
import VistaAdquisiciones from './components/Adquisiciones/VistaAdquisiciones'
import ClasificacionABC from './components/ClasificacionABC'
import DashboardInventario from './components/DashboardInventario'
import EscanerCodigo from './components/EscanerCodigo'
import EtiquetasDeUbicaciones from './components/EtiquetasDeUbicaciones'
import HistorialMovimientos from './components/HistorialMovimientos'
import ListaProductos from './components/ListaProductos'
import SalidaFacil from './components/SalidaFacil'
import VistaCancelacion from './components/VistaCancelacion'
import WizardMovimiento from './components/WizardMovimiento'
import { extraerGrupoIdEscaneada, extraerUbicacionIdEscaneada } from './constants'

// Campo solo recibe material y registra lo que usa (+ Movimiento) — nada de dashboard de
// stock, historial, validación ni crear solicitudes: eso lo coordina Yajaira directamente.
export default function Inventario() {
  const { user } = useAuth()
  const { showToast } = useToast()
  const esCampo = user?.rol === 'campo'
  const vistaInicio = esCampo ? 'recepcion-campo' : 'dashboard'
  const [vista, setVista] = useState(vistaInicio)
  const [ubicacionFiltro, setUbicacionFiltro] = useState(null)
  const [grupoFiltro, setGrupoFiltro] = useState(null)
  const [productoPreseleccionado, setProductoPreseleccionado] = useState(null)
  const [productoParaSolicitud, setProductoParaSolicitud] = useState(null)
  const [recargar, setRecargar] = useState(0)
  const [mostrarEscanerUbicacion, setMostrarEscanerUbicacion] = useState(false)
  const [mostrarEtiquetasUbicaciones, setMostrarEtiquetasUbicaciones] = useState(false)

  const puedeCancelar = ['inventario', 'superadmin'].includes(user?.rol)
  const puedeVerHistorial = ['inventario', 'administrador', 'superadmin'].includes(user?.rol)
  const puedeGestionarCatalogo = ['inventario', 'administrador', 'superadmin'].includes(user?.rol)

  const handleVerUbicacion = (ubicacionId) => {
    setGrupoFiltro(null)
    setUbicacionFiltro(ubicacionId)
    setVista('lista')
  }

  const handleVerGrupo = (grupoId) => {
    setUbicacionFiltro(null)
    setGrupoFiltro(grupoId)
    setVista('lista')
  }

  // El mismo escáner detecta tanto la etiqueta de una ubicación (UBICACION:) como la de un
  // grupo de materiales (GRUPO:) — ver constants.js. Si no coincide con ninguna, se asume que
  // escanearon la etiqueta de un producto por error.
  const handleDetectadoUbicacion = (texto) => {
    setMostrarEscanerUbicacion(false)
    const grupoId = extraerGrupoIdEscaneada(texto)
    if (grupoId) {
      handleVerGrupo(grupoId)
      return
    }
    const ubicacionId = extraerUbicacionIdEscaneada(texto)
    if (!ubicacionId) {
      showToast('Ese código no es de una ubicación ni de un grupo. ¿Escaneaste la etiqueta de un producto?', 'error')
      return
    }
    handleVerUbicacion(ubicacionId)
  }

  const handleNuevoMovimiento = (producto = null) => {
    // Campo usa la versión "fácil" (escanear/escribir código, cantidad, destino) en vez del
    // wizard completo — nunca registra entradas ni necesita las opciones de compra/combustible
    // avanzadas, así que ni siquiera llega a ListaProductos para preseleccionar un producto.
    if (esCampo) {
      setVista('salida-facil')
      return
    }
    setProductoPreseleccionado(producto)
    setVista('movimiento')
    window.scrollTo(0, 0)
  }

  const handleVolver = () => {
    setVista(vistaInicio)
    setUbicacionFiltro(null)
    setGrupoFiltro(null)
    setProductoPreseleccionado(null)
    setProductoParaSolicitud(null)
  }

  const handleSolicitarMaterial = (producto) => {
    setProductoParaSolicitud(producto)
    setVista('adquisiciones')
  }

  // Guardar un movimiento solo refresca datos: la pantalla no se cierra sola.
  const handleGuardado = () => setRecargar((r) => r + 1)

  const wizard = vista === 'movimiento' && (
    <WizardMovimiento
      productoPreseleccionado={productoPreseleccionado}
      onVolver={() => setVista(productoPreseleccionado ? 'lista' : vistaInicio)}
      onGuardado={handleGuardado}
    />
  )

  // La lista sigue montada (oculta) mientras se registra un movimiento abierto desde ella, para
  // regresar con la misma ubicación, grupo y búsqueda.
  if (vista === 'lista' || (vista === 'movimiento' && productoPreseleccionado)) {
    return (
      <>
        {wizard}
        <div hidden={vista !== 'lista'}>
          <ListaProductos
            ubicacionInicial={ubicacionFiltro}
            grupoInicial={grupoFiltro}
            recargar={recargar}
            onVolver={handleVolver}
            onNuevoMovimiento={handleNuevoMovimiento}
            onProductoCreado={() => setRecargar((r) => r + 1)}
          />
        </div>
      </>
    )
  }

  if (wizard) return wizard

  if (vista === 'salida-facil') {
    return (
      <SalidaFacil
        onVolver={handleVolver}
        onGuardado={() => {
          handleGuardado()
          handleVolver()
        }}
      />
    )
  }

  if (vista === 'cancelacion' && puedeCancelar) {
    return <VistaCancelacion onVolver={handleVolver} onCambio={() => setRecargar((r) => r + 1)} />
  }

  if (vista === 'historial' && puedeVerHistorial) {
    return <HistorialMovimientos onVolver={handleVolver} />
  }

  if (vista === 'clasificacion-abc' && !esCampo) {
    return <ClasificacionABC onVolver={handleVolver} />
  }

  if (vista === 'adquisiciones') {
    return (
      <div className="min-h-svh bg-bg pb-10">
        <header className="sticky top-0 z-10 border-b border-border bg-bg px-4 py-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleVolver}
              className="flex h-10 w-10 items-center justify-center rounded-full border border-border text-text-secondary hover:border-accent hover:text-text"
            >
              ←
            </button>
            <div>
              <h1 className="font-bold text-highlight">Adquisiciones</h1>
              <p className="text-xs text-text-secondary">Solicitudes, envíos y recepción de material</p>
            </div>
          </div>
        </header>
        <div className="px-4 py-5">
          <VistaAdquisiciones onVolver={handleVolver} prefill={productoParaSolicitud} />
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-svh bg-bg">
      <header className="sticky top-0 z-10 border-b border-border bg-bg">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4">
          <div className="flex items-center gap-3">
            <Link
              to="/dashboard"
              className="flex h-10 w-10 items-center justify-center rounded-full border border-border text-text-secondary hover:border-accent hover:text-text"
            >
              ←
            </Link>
            <div>
              <h1 className="font-bold text-highlight">
                {esCampo ? 'Recepción de material' : 'Inventario'}
              </h1>
              <p className="text-xs text-text-secondary">
                {esCampo ? 'Confirma lo que llegó al rancho' : 'Materiales, alimento, herramienta y combustibles'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {!esCampo && (
              <button
                type="button"
                onClick={() => setVista('adquisiciones')}
                className="flex items-center gap-2 rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-text-secondary transition hover:border-accent hover:text-text"
              >
                📦 Adquisiciones
              </button>
            )}
            {puedeCancelar && (
              <button
                type="button"
                onClick={() => setVista('cancelacion')}
                className="flex items-center gap-2 rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-text-secondary transition hover:border-accent hover:text-text"
              >
                ✗ Cancelar
              </button>
            )}
            {puedeVerHistorial && (
              <button
                type="button"
                onClick={() => setVista('historial')}
                className="flex items-center gap-2 rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-text-secondary transition hover:border-accent hover:text-text"
              >
                📜 Historial
              </button>
            )}
            {!esCampo && puedeGestionarCatalogo && (
              <button
                type="button"
                onClick={() => setMostrarEscanerUbicacion(true)}
                className="flex items-center gap-2 rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-text-secondary transition hover:border-accent hover:text-text"
              >
                📷 Escanear
              </button>
            )}
            {!esCampo && (
              <button
                type="button"
                onClick={() => setVista('clasificacion-abc')}
                className="flex items-center gap-2 rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-text-secondary transition hover:border-accent hover:text-text"
              >
                🎯 Clasificación ABC
              </button>
            )}
            <button
              type="button"
              onClick={() => handleNuevoMovimiento(null)}
              style={{ minHeight: '44px' }}
              className="rounded-xl bg-accent px-4 text-sm font-bold text-highlight transition hover:opacity-90"
            >
              + Movimiento
            </button>
          </div>
        </div>
      </header>

      {esCampo ? (
        <div className="px-4 py-5">
          <RecepcionMaterialCampo />
        </div>
      ) : (
        <DashboardInventario
          recargar={recargar}
          onVerUbicacion={handleVerUbicacion}
          onSolicitarMaterial={handleSolicitarMaterial}
          onImprimirEtiquetas={() => setMostrarEtiquetasUbicaciones(true)}
        />
      )}

      {mostrarEscanerUbicacion && (
        <EscanerCodigo onDetectado={handleDetectadoUbicacion} onCerrar={() => setMostrarEscanerUbicacion(false)} />
      )}

      {mostrarEtiquetasUbicaciones && (
        <EtiquetasDeUbicaciones onCerrar={() => setMostrarEtiquetasUbicaciones(false)} />
      )}
    </div>
  )
}
