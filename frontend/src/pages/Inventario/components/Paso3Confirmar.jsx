import { TIEMPO_COMIDA_LABELS, UNIDAD_LABELS, esProductoCombustible, hoyLocalISO } from '../constants'

export default function Paso3Confirmar({
  form, productoSeleccionado, stockResultante, guardando, onGuardar, vehiculos = [], generadores = [],
}) {
  const unidad = UNIDAD_LABELS[productoSeleccionado?.unidad_medida]
  const dejaEnCero = stockResultante <= 0
  const dejaEnMinimo =
    !dejaEnCero &&
    productoSeleccionado?.stock_minimo > 0 &&
    stockResultante <= Number(productoSeleccionado.stock_minimo)

  const esCombustible = esProductoCombustible(productoSeleccionado)
  const esAlimento = Boolean(productoSeleccionado?.es_alimento_personal)
  const fechaAnterior = form.fecha_movimiento !== hoyLocalISO()
  const vehiculoSeleccionado = esCombustible
    ? vehiculos.find((v) => Number(v.id) === Number(form.vehiculo))
    : null
  const generadorSeleccionado = esCombustible
    ? generadores.find((g) => Number(g.id) === Number(form.generador))
    : null

  return (
    <div className="flex flex-col gap-5">
      <div className="rounded-2xl border border-border bg-card p-5">
        <p className="mb-3 text-sm font-semibold text-text-secondary">Resumen del movimiento</p>

        <div className="flex flex-col gap-2 text-sm">
          <div className="flex justify-between">
            <span className="text-text-secondary">Producto</span>
            <span className="text-right font-semibold text-text">{productoSeleccionado?.descripcion}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-text-secondary">Tipo</span>
            <span className="font-semibold text-text">📤 Salida</span>
          </div>
          <div className="flex justify-between">
            <span className="text-text-secondary">Cantidad</span>
            <span className="font-mono font-semibold text-text">{form.cantidad} {unidad}</span>
          </div>
          {fechaAnterior && (
            <div className="flex justify-between">
              <span className="text-text-secondary">Fecha</span>
              <span className="font-semibold text-warning">
                {new Date(`${form.fecha_movimiento}T00:00:00`).toLocaleDateString('es-MX')}
              </span>
            </div>
          )}
          {esAlimento && (
            <>
              <div className="flex justify-between">
                <span className="text-text-secondary">Para</span>
                <span className="font-semibold text-text">{TIEMPO_COMIDA_LABELS[form.tiempo_comida]}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-secondary">Lo sacó</span>
                <span className="font-semibold text-text">{form.retirado_por_nombre}</span>
              </div>
            </>
          )}
          {vehiculoSeleccionado && (
            <div className="flex justify-between">
              <span className="text-text-secondary">Vehículo</span>
              <span className="text-right font-semibold text-text">
                {vehiculoSeleccionado.nombre} — {vehiculoSeleccionado.marca} {vehiculoSeleccionado.modelo}
              </span>
            </div>
          )}
          {generadorSeleccionado && (
            <div className="flex justify-between">
              <span className="text-text-secondary">Generador</span>
              <span className="text-right font-semibold text-text">{generadorSeleccionado.nombre_display}</span>
            </div>
          )}
          {!esAlimento && form.en_resguardo && (
            <div className="flex justify-between">
              <span className="text-text-secondary">📦 Guardado en</span>
              <span className="text-right font-semibold text-highlight">{form.resguardo_lugar}</span>
            </div>
          )}
          <div className="flex justify-between border-t border-border pt-2">
            <span className="text-text-secondary">Stock actual</span>
            <span className="font-mono text-text">{productoSeleccionado?.stock_actual} {unidad}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-text-secondary">Stock resultante</span>
            <span className="font-mono text-lg font-bold text-highlight">{stockResultante} {unidad}</span>
          </div>
        </div>
      </div>

      {dejaEnCero && (
        <p className="rounded-xl border border-error/40 bg-error/10 px-4 py-3 text-center text-sm font-semibold text-error">
          ⚠️ Esta salida dejará el stock en {stockResultante <= 0 ? '0' : stockResultante}.
        </p>
      )}

      {dejaEnMinimo && (
        <p className="rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-center text-sm font-semibold text-warning">
          ⚠️ Este producto quedará en stock mínimo.
        </p>
      )}

      <button
        type="button"
        onClick={onGuardar}
        disabled={guardando}
        style={{ minHeight: '56px' }}
        className="w-full rounded-xl bg-accent text-base font-bold text-highlight transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {guardando ? 'Guardando…' : 'Confirmar movimiento'}
      </button>
    </div>
  )
}
