import { useCallback, useEffect, useRef, useState } from 'react'

import {
  autorizarSolicitud,
  darEntradaRecepcion,
  getCategorias,
  getComparativoSolicitud,
  getRecepciones,
  getSiguienteCodigoProducto,
  getSolicitud,
  getUbicaciones,
  rechazarSolicitud,
} from '../../../../api/inventario'
import { useAuth } from '../../../../hooks/useAuth'
import { useConfirm } from '../../../../hooks/useConfirm'
import { useToast } from '../../../../hooks/useToast'
import { AREA_LABELS, ESTADO_ITEM_CONFIG, ESTADO_SOLICITUD_CONFIG } from '../../constants'

const ROLES_AUTORIZAN = ['inventario', 'administrador', 'superadmin']
const ROLES_COMPRAN = ['operaciones', 'inventario', 'administrador', 'superadmin']
const ROLES_ENVIAN = ['inventario', 'operaciones', 'administrador', 'superadmin']
const ROLES_RECIBEN = ['campo', 'inventario', 'administrador', 'superadmin']
// Mismos roles que ven el comparativo, dan entrada de inventario y revisan lo que reportó Campo.
const ROLES_COMPARATIVO = ['inventario', 'administrador', 'superadmin']

const TIMELINE = [
  { estados: ['borrador', 'enviada', 'autorizada', 'rechazada', 'en_compra', 'enviada_rancho', 'recibida_parcial', 'recibida_completa'], label: 'Solicitud' },
  { estados: ['autorizada', 'en_compra', 'enviada_rancho', 'recibida_parcial', 'recibida_completa'], label: 'Lista para compra' },
  { estados: ['en_compra', 'enviada_rancho', 'recibida_parcial', 'recibida_completa'], label: 'Compra' },
  { estados: ['enviada_rancho', 'recibida_parcial', 'recibida_completa'], label: 'Envío' },
  { estados: ['recibida_parcial', 'recibida_completa'], label: 'Recepción' },
]

function formatFecha(fecha) {
  if (!fecha) return ''
  return new Date(fecha).toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' })
}

export default function DetalleSolicitud({ solicitudId, onVolver, onAbrirCompra, onAbrirEnvio, onAbrirRecepcion }) {
  const { user } = useAuth()
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [solicitud, setSolicitud] = useState(null)
  const [comparativo, setComparativo] = useState(null)
  const [recepciones, setRecepciones] = useState([])
  const [ubicaciones, setUbicaciones] = useState([])
  const [categorias, setCategorias] = useState([])
  const [ubicacionPorItem, setUbicacionPorItem] = useState({})
  const [productoNuevoPorItem, setProductoNuevoPorItem] = useState({})
  const [loading, setLoading] = useState(true)
  const [notas, setNotas] = useState('')
  const [procesando, setProcesando] = useState(false)
  const ultimaUbicacion = useRef({})

  const cargar = useCallback(async () => {
    setLoading(true)
    try {
      const { data } = await getSolicitud(solicitudId)
      setSolicitud(data)
      if (ROLES_COMPARATIVO.includes(user?.rol)) {
        try {
          const { data: comp } = await getComparativoSolicitud(solicitudId)
          setComparativo(comp)
        } catch {
          setComparativo(null)
        }
        try {
          const { data: reps } = await getRecepciones(solicitudId)
          setRecepciones(reps)
          setUbicacionPorItem((actual) => {
            const siguiente = { ...actual }
            reps.forEach((rec) => {
              rec.items.forEach((item) => {
                if (siguiente[item.id] === undefined) {
                  siguiente[item.id] = item.item_solicitud_detalle?.producto_detalle?.ubicacion ?? ''
                }
              })
            })
            return siguiente
          })
        } catch {
          setRecepciones([])
        }
        try {
          const { data: ubis } = await getUbicaciones()
          setUbicaciones(ubis)
        } catch {
          setUbicaciones([])
        }
        try {
          const { data: cats } = await getCategorias()
          setCategorias(cats)
        } catch {
          setCategorias([])
        }
      }
    } finally {
      setLoading(false)
    }
  }, [solicitudId, user?.rol])

  useEffect(() => { cargar() }, [cargar])

  if (loading || !solicitud) {
    return <p className="text-center text-sm text-text-secondary">Cargando solicitud…</p>
  }

  const cfg = ESTADO_SOLICITUD_CONFIG[solicitud.estado] ?? ESTADO_SOLICITUD_CONFIG.borrador
  const pasoActivo = TIMELINE.filter((t) => t.estados.includes(solicitud.estado)).length

  const handleAutorizar = async () => {
    const confirmado = await confirm({
      titulo: '¿Autorizar esta solicitud?',
      mensaje: `${solicitud.folio} quedará lista para que operaciones registre el envío.`,
      confirmText: 'Sí, autorizar',
      cancelText: 'Cancelar',
      variante: 'pregunta',
    })
    if (!confirmado) return
    setProcesando(true)
    try {
      await autorizarSolicitud(solicitud.id, { notas_autorizacion: notas })
      showToast('✅ Solicitud autorizada', 'exito')
      setNotas('')
      cargar()
    } catch {
      showToast('No se pudo autorizar la solicitud.', 'error')
    } finally {
      setProcesando(false)
    }
  }

  const handleRechazar = async () => {
    if (!notas.trim()) {
      showToast('Indica el motivo del rechazo en las notas.', 'alerta')
      return
    }
    const confirmado = await confirm({
      titulo: '¿Rechazar esta solicitud?',
      mensaje: notas,
      confirmText: 'Sí, rechazar',
      cancelText: 'Cancelar',
      variante: 'peligro',
    })
    if (!confirmado) return
    setProcesando(true)
    try {
      await rechazarSolicitud(solicitud.id, { notas_autorizacion: notas })
      showToast('Solicitud rechazada', 'alerta')
      setNotas('')
      cargar()
    } catch {
      showToast('No se pudo rechazar la solicitud.', 'error')
    } finally {
      setProcesando(false)
    }
  }

  // Producto nuevo: al elegir (o cambiar) la ubicación se propone el siguiente código de esa
  // serie, saltando los ya asignados a otros productos nuevos de esta misma solicitud.
  const handleUbicacionNueva = async (itemId, ubicacionId) => {
    ultimaUbicacion.current[itemId] = ubicacionId
    setUbicacionPorItem((actual) => ({ ...actual, [itemId]: ubicacionId }))
    setProductoNuevoPorItem((actual) => ({ ...actual, [itemId]: { ...actual[itemId], codigo: '' } }))
    if (!ubicacionId) return
    try {
      const { data } = await getSiguienteCodigoProducto(ubicacionId)
      if (ultimaUbicacion.current[itemId] !== ubicacionId) return
      setProductoNuevoPorItem((actual) => {
        const usados = new Set(
          Object.entries(actual)
            .filter(([id]) => id !== String(itemId))
            .map(([, datos]) => datos.codigo),
        )
        let numero = Number(data.siguiente_codigo.split('-').pop())
        let codigo = data.siguiente_codigo
        while (usados.has(codigo)) {
          numero += 1
          codigo = `${data.prefijo}-${String(numero).padStart(3, '0')}`
        }
        return { ...actual, [itemId]: { ...actual[itemId], codigo } }
      })
    } catch {
      showToast('No se pudo sugerir el código. Escríbelo a mano.', 'alerta')
    }
  }

  const handleDarEntrada = async (recepcionId, items) => {
    const itemsNuevos = items.filter(
      (item) => item.cantidad_recibida > 0 && !item.item_solicitud_detalle?.producto_detalle,
    )
    const faltantes = itemsNuevos.filter((item) => {
      const datos = productoNuevoPorItem[item.id] ?? {}
      return !datos.codigo?.trim() || !datos.categoria || !ubicacionPorItem[item.id]
    })
    if (faltantes.length > 0) {
      showToast(
        'Captura código, categoría y ubicación para cada producto nuevo antes de dar entrada.',
        'alerta',
      )
      return
    }

    const confirmado = await confirm({
      titulo: '¿Dar entrada a este material?',
      mensaje: itemsNuevos.length > 0
        ? 'El stock subirá con las cantidades reportadas. Los productos nuevos quedarán dados de alta en el catálogo con su código y QR.'
        : 'El stock del inventario subirá con las cantidades que reportó quien recibió, en la ubicación elegida.',
      confirmText: 'Sí, dar entrada',
      cancelText: 'Cancelar',
      variante: 'pregunta',
    })
    if (!confirmado) return

    const ubicacionesElegidas = {}
    const productosNuevos = {}
    items.forEach((item) => {
      if (ubicacionPorItem[item.id]) ubicacionesElegidas[item.id] = ubicacionPorItem[item.id]
      if (!item.item_solicitud_detalle?.producto_detalle && productoNuevoPorItem[item.id]) {
        const { codigo, categoria } = productoNuevoPorItem[item.id]
        productosNuevos[item.id] = { codigo: codigo.trim(), categoria }
      }
    })

    setProcesando(true)
    try {
      await darEntradaRecepcion(solicitud.id, recepcionId, ubicacionesElegidas, productosNuevos)
      showToast('✅ Entrada confirmada — el stock se actualizó', 'exito')
      cargar()
    } catch (error) {
      const pendientes = error?.response?.data?.productos_nuevos_pendientes
      if (pendientes?.length) {
        showToast(pendientes[0].detail || 'Revisa los datos de los productos nuevos.', 'error')
      } else {
        showToast('No se pudo dar entrada.', 'error')
      }
    } finally {
      setProcesando(false)
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="rounded-2xl border border-border bg-card p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="font-mono text-xs text-text-secondary">{solicitud.folio}</p>
            <h2 className="text-xl font-bold text-text">{AREA_LABELS[solicitud.area]}</h2>
          </div>
          <span className={`shrink-0 rounded-full border px-3 py-1 text-xs font-bold ${cfg.badge}`}>{cfg.label}</span>
        </div>
        <p className="mt-3 text-sm text-text-secondary">{solicitud.descripcion_necesidad}</p>
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-secondary">
          <span>Solicitó: {solicitud.solicitante_detalle?.nombre}</span>
          <span>Fecha de solicitud: {formatFecha(solicitud.created_at)}</span>
          {solicitud.autorizado_por_detalle && <span>Autorizó: {solicitud.autorizado_por_detalle.nombre}</span>}
        </div>
        {solicitud.notas_autorizacion && (
          <p className="mt-2 rounded-lg bg-bg px-3 py-2 text-xs text-text-secondary">
            📝 {solicitud.notas_autorizacion}
          </p>
        )}
      </div>

      {solicitud.estado !== 'rechazada' && (
        <div className="rounded-2xl border border-border bg-card p-5">
          <div className="flex items-center gap-0 overflow-x-auto">
            {TIMELINE.map((t, i) => (
              <div key={t.label} className="flex items-center">
                <div className="flex flex-col items-center gap-1">
                  <div
                    className={`flex h-6 w-6 items-center justify-center rounded-full text-[10px] font-bold ${
                      i < pasoActivo ? 'bg-highlight text-bg' : 'bg-border/60 text-text-secondary'
                    }`}
                  >
                    {i < pasoActivo ? '✓' : i + 1}
                  </div>
                  <span className="whitespace-nowrap text-[10px] text-text-secondary">{t.label}</span>
                </div>
                {i < TIMELINE.length - 1 && (
                  <div className={`mx-2 h-px w-8 ${i < pasoActivo - 1 ? 'bg-highlight' : 'bg-border'}`} />
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-2xl border border-border bg-card p-5">
        <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-text-secondary">
          Materiales ({solicitud.items.length})
        </p>
        <div className="flex flex-col gap-2">
          {solicitud.items.map((item) => (
            <div key={item.id} className="rounded-lg border border-border bg-bg px-3 py-2.5">
              <p className="text-sm font-semibold text-text">
                {item.producto_detalle?.descripcion || item.descripcion_libre}
                {item.es_producto_nuevo && <span className="ml-2 text-xs text-warning">(nuevo)</span>}
              </p>
              <p className="text-xs text-text-secondary">
                Solicitado: {item.cantidad_solicitada} {item.unidad} · Enviado: {item.cantidad_enviada} · Recibido: {item.cantidad_recibida}
              </p>
            </div>
          ))}
        </div>
      </div>

      {solicitud.compra && (
        <div className="rounded-2xl border border-border bg-card p-5">
          <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-text-secondary">Compra</p>
          <div className="flex items-start gap-4">
            <img
              src={solicitud.compra.foto_factura}
              alt="Factura"
              className="h-20 w-20 shrink-0 rounded-xl border border-border object-cover"
            />
            <div className="flex flex-col gap-0.5 text-sm">
              <p className="font-semibold text-text">
                Compró: {solicitud.compra.comprado_por_detalle?.nombre}
              </p>
              <p className="text-text-secondary">Monto: ${solicitud.compra.monto_total}</p>
              {(solicitud.compra.proveedor_ref_detalle?.nombre || solicitud.compra.proveedor) && (
                <p className="text-text-secondary">
                  Proveedor: {solicitud.compra.proveedor_ref_detalle?.nombre || solicitud.compra.proveedor}
                </p>
              )}
              <p className="text-text-secondary">Fecha: {solicitud.compra.fecha_compra}</p>
              {solicitud.compra.notas && <p className="text-text-secondary">📝 {solicitud.compra.notas}</p>}
            </div>
          </div>
          {solicitud.estado === 'en_compra' && ROLES_COMPRAN.includes(user?.rol) && (
            <button
              type="button"
              onClick={() => onAbrirCompra(solicitud)}
              className="mt-3 text-sm font-semibold text-highlight hover:underline"
            >
              ✏️ Editar compra
            </button>
          )}
        </div>
      )}

      {recepciones.length > 0 && (
        <div className="flex flex-col gap-4">
          {recepciones.map((rec) => (
            <div key={rec.id} className="rounded-2xl border border-border bg-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
                    Recepción — {formatFecha(rec.fecha_recepcion)}
                  </p>
                  <p className="text-sm text-text-secondary">
                    Recibió: {rec.recibido_por_detalle?.nombre}
                  </p>
                </div>
                <div className="flex shrink-0 flex-wrap justify-end gap-2">
                  <span className="rounded-full border border-border px-2.5 py-1 text-xs font-bold text-text-secondary">
                    {rec.estado_general_display}
                  </span>
                  {rec.en_yarda !== null && (
                    <span
                      className={`rounded-full border px-2.5 py-1 text-xs font-bold ${
                        rec.en_yarda
                          ? 'border-highlight/40 bg-highlight/10 text-highlight'
                          : 'border-warning/40 bg-warning/10 text-warning'
                      }`}
                    >
                      📍 {rec.en_yarda ? 'Ya está en la yarda' : 'Aún no está en la yarda'}
                    </span>
                  )}
                </div>
              </div>

              <div className="mt-3 flex flex-col gap-2">
                {rec.items.map((item) => {
                  const cfgItem = ESTADO_ITEM_CONFIG[item.estado_item] ?? ESTADO_ITEM_CONFIG.ok
                  return (
                    <div key={item.id} className="rounded-lg border border-border bg-bg px-3 py-2">
                      <p className="text-sm text-text">
                        {cfgItem.icon} {item.item_solicitud_detalle?.producto_detalle?.descripcion
                          || item.item_solicitud_detalle?.descripcion_libre}
                        <span className="text-text-secondary"> — {item.cantidad_recibida} {cfgItem.label}</span>
                      </p>
                      {item.notas && <p className="mt-1 text-xs text-text-secondary">📝 {item.notas}</p>}
                      {item.foto && (
                        <img
                          src={item.foto}
                          alt="Evidencia del ítem"
                          className="mt-2 h-16 w-16 rounded-lg border border-border object-cover"
                        />
                      )}
                      {!rec.entrada_confirmada && !item.item_solicitud_detalle?.producto_detalle && (
                        <div className="mt-2 flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2">
                          <p className="text-xs font-semibold text-warning">
                            ⚠️ Producto nuevo — no existe en catálogo. Captura sus datos para darlo de alta con código y QR.
                          </p>
                          <div className="grid grid-cols-2 gap-2">
                            <label className="flex flex-col gap-1 text-xs text-text-secondary">
                              Código *
                              <input
                                value={productoNuevoPorItem[item.id]?.codigo ?? ''}
                                onChange={(e) =>
                                  setProductoNuevoPorItem((actual) => ({
                                    ...actual,
                                    [item.id]: { ...actual[item.id], codigo: e.target.value },
                                  }))
                                }
                                placeholder="Elige la ubicación"
                                style={{ minHeight: '44px' }}
                                className="rounded-lg border border-border bg-bg px-2 text-sm text-text"
                              />
                            </label>
                            <label className="flex flex-col gap-1 text-xs text-text-secondary">
                              Categoría *
                              <select
                                value={productoNuevoPorItem[item.id]?.categoria ?? ''}
                                onChange={(e) =>
                                  setProductoNuevoPorItem((actual) => ({
                                    ...actual,
                                    [item.id]: { ...actual[item.id], categoria: e.target.value },
                                  }))
                                }
                                style={{ minHeight: '44px' }}
                                className="rounded-lg border border-border bg-bg px-2 text-sm text-text"
                              >
                                <option value="">Elegir…</option>
                                {categorias.map((c) => (
                                  <option key={c.id} value={c.id}>{c.icono} {c.nombre}</option>
                                ))}
                              </select>
                            </label>
                          </div>
                          <label className="flex flex-col gap-1 text-xs text-text-secondary">
                            📍 Ubicación *
                            <select
                              value={ubicacionPorItem[item.id] ?? ''}
                              onChange={(e) => handleUbicacionNueva(item.id, e.target.value)}
                              style={{ minHeight: '44px' }}
                              className="rounded-lg border border-border bg-bg px-2 text-sm text-text"
                            >
                              <option value="">Elegir…</option>
                              {ubicaciones.map((u) => (
                                <option key={u.id} value={u.id}>{u.nombre_display}</option>
                              ))}
                            </select>
                          </label>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>

              {rec.audio && (
                <div className="mt-3">
                  <p className="mb-1 text-xs font-semibold text-text-secondary">🎙️ Nota de voz</p>
                  <audio controls src={rec.audio} className="h-10 w-full" />
                </div>
              )}

              {rec.notas && (
                <p className="mt-3 rounded-lg bg-bg px-3 py-2 text-xs text-text-secondary">📝 {rec.notas}</p>
              )}

              {rec.entrada_confirmada ? (
                <p className="mt-3 rounded-lg border border-highlight/40 bg-highlight/10 px-3 py-2 text-xs font-semibold text-highlight">
                  ✅ Entrada confirmada por {rec.entrada_confirmada_por_detalle?.nombre} — {formatFecha(rec.entrada_confirmada_en)}
                </p>
              ) : (
                ROLES_COMPARATIVO.includes(user?.rol) && (
                  <button
                    type="button"
                    onClick={() => handleDarEntrada(rec.id, rec.items)}
                    disabled={procesando}
                    style={{ minHeight: '52px' }}
                    className="mt-3 w-full rounded-xl bg-accent text-sm font-bold text-highlight transition hover:opacity-90 disabled:opacity-50"
                  >
                    📥 Dar entrada
                  </button>
                )
              )}
            </div>
          ))}
        </div>
      )}

      {comparativo && (
        <div className="rounded-2xl border border-border bg-card p-5">
          <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-text-secondary">
            Comparativo enviado vs. recibido
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-text-secondary">
                <tr>
                  <th className="px-2 py-1">Ítem</th>
                  <th className="px-2 py-1">Solicitado</th>
                  <th className="px-2 py-1">Enviado</th>
                  <th className="px-2 py-1">Recibido</th>
                  <th className="px-2 py-1">Diferencia</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {comparativo.items.map((item) => (
                  <tr key={item.item_solicitud} className={Number(item.diferencia) !== 0 ? 'text-warning' : 'text-text'}>
                    <td className="px-2 py-2">{item.nombre}</td>
                    <td className="px-2 py-2 font-mono">{item.cantidad_solicitada}</td>
                    <td className="px-2 py-2 font-mono">{item.cantidad_enviada}</td>
                    <td className="px-2 py-2 font-mono">{item.cantidad_recibida}</td>
                    <td className="px-2 py-2 font-mono">
                      {Number(item.diferencia) !== 0 ? `${item.diferencia} ⚠️` : '✅'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {solicitud.estado === 'enviada' && ROLES_AUTORIZAN.includes(user?.rol) && (
        <div className="rounded-2xl border border-border bg-card p-5">
          <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-text-secondary">Autorización</p>
          <textarea
            rows={2}
            value={notas}
            onChange={(e) => setNotas(e.target.value)}
            placeholder="Notas (obligatorias si rechazas)"
            className="w-full rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight"
          />
          <div className="mt-3 flex gap-3">
            <button
              type="button"
              onClick={handleRechazar}
              disabled={procesando}
              style={{ minHeight: '52px' }}
              className="flex-1 rounded-xl border border-error text-sm font-bold text-error transition hover:bg-error/10 disabled:opacity-50"
            >
              Rechazar
            </button>
            <button
              type="button"
              onClick={handleAutorizar}
              disabled={procesando}
              style={{ minHeight: '52px' }}
              className="flex-1 rounded-xl bg-accent text-sm font-bold text-highlight transition hover:opacity-90 disabled:opacity-50"
            >
              Autorizar
            </button>
          </div>
        </div>
      )}

      {solicitud.estado === 'autorizada' && ROLES_COMPRAN.includes(user?.rol) && (
        <button
          type="button"
          onClick={() => onAbrirCompra(solicitud)}
          style={{ minHeight: '56px' }}
          className="w-full rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90"
        >
          💰 Registrar compra
        </button>
      )}

      {solicitud.estado === 'en_compra' && ROLES_ENVIAN.includes(user?.rol) && (
        <button
          type="button"
          onClick={() => onAbrirEnvio(solicitud)}
          style={{ minHeight: '56px' }}
          className="w-full rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90"
        >
          🚚 Registrar envío
        </button>
      )}

      {['enviada_rancho', 'recibida_parcial'].includes(solicitud.estado) && ROLES_RECIBEN.includes(user?.rol) && (
        <button
          type="button"
          onClick={() => onAbrirRecepcion(solicitud)}
          style={{ minHeight: '56px' }}
          className="w-full rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90"
        >
          📥 Registrar recepción
        </button>
      )}

      <button
        type="button"
        onClick={onVolver}
        className="py-1 text-center text-sm text-text-secondary hover:text-text"
      >
        ← Volver a la lista
      </button>
    </div>
  )
}
