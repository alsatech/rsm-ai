import { useCallback, useEffect, useState } from 'react'

import { bajaEmpleado, deleteEmpleado, getEmpleado, mensajeError, reactivarEmpleado } from '../../../api/personal'
import { useConfirm } from '../../../hooks/useConfirm'
import { useToast } from '../../../hooks/useToast'
import { ICONO_INCIDENCIA, TIPOS_DOCUMENTO, TIPOS_FAMILIAR, TIPOS_INCIDENCIA, btnSecundario, formatFecha, formatMoneda } from '../constants'
import FormularioEmpleado from './FormularioEmpleado'
import PrestamosEmpleado from './PrestamosEmpleado'
import Vacaciones from './Vacaciones'
import SeccionCRUD from './SeccionCRUD'

const SUBTABS = [
  ['datos', 'Datos'], ['familia', 'Familia'], ['documentos', 'Documentos'], ['vacaciones', 'Vacaciones'], ['incidencias', 'Incidencias'],
  ['capacitacion', 'Capacitación'], ['equipo', 'Equipo'], ['prestamos', 'Préstamos'],
]

function Dato({ label, valor }) {
  if (valor === null || valor === undefined || valor === '') return null
  return (
    <div>
      <p className="text-xs text-text-secondary">{label}</p>
      <p className="whitespace-pre-line break-words text-sm text-text">{valor}</p>
    </div>
  )
}

function Bloque({ titulo, children }) {
  return (
    <section className="rounded-2xl border border-border bg-card p-4">
      <h3 className="mb-3 font-bold text-highlight">{titulo}</h3>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{children}</div>
    </section>
  )
}

function Datos({ e }) {
  const domicilio = [e.calle, e.colonia, e.cp && `CP ${e.cp}`, e.ciudad].filter(Boolean).join(', ')
  return (
    <div className="flex flex-col gap-4">
      <Bloque titulo="Empleo">
        <Dato label="Puesto" valor={e.puesto} /><Dato label="Área" valor={e.area} />
        <Dato label="Entrada a laborar" valor={formatFecha(e.fecha_ingreso)} /><Dato label="Ingreso IMSS" valor={formatFecha(e.fecha_ingreso_imss)} />
        <Dato label="Alta IMSS por la AC" valor={formatFecha(e.alta_imss_ac)} /><Dato label="Crédito Infonavit" valor={e.credito_infonavit} />
        <Dato label="Sueldo semanal" valor={e.sueldo_semanal && formatMoneda(e.sueldo_semanal)} /><Dato label="Expectativas salariales" valor={e.expectativas_salariales} />
        <Dato label="Fecha de baja" valor={formatFecha(e.fecha_baja)} /><Dato label="Motivo de baja" valor={e.motivo_baja} />
      </Bloque>
      <Bloque titulo="Identificación">
        <Dato label="Nacimiento" valor={e.fecha_nacimiento && `${formatFecha(e.fecha_nacimiento)}${e.edad != null ? ` (${e.edad} años)` : ''}`} />
        <Dato label="Lugar de nacimiento" valor={e.lugar_nacimiento} /><Dato label="CURP" valor={e.curp} /><Dato label="RFC" valor={e.rfc} />
        <Dato label="NSS" valor={e.nss} /><Dato label="INE" valor={e.ine} />
      </Bloque>
      <Bloque titulo="Contacto y domicilio">
        <Dato label="Teléfono" valor={e.telefono} /><Dato label="WhatsApp" valor={e.usa_whatsapp === null ? '' : e.usa_whatsapp ? 'Sí' : 'No'} />
        <Dato label="Domicilio" valor={domicilio} /><Dato label="Vivienda" valor={[e.vivienda, e.vivienda_detalle].filter(Boolean).join(' · ')} />
      </Bloque>
      <Bloque titulo="Datos bancarios"><Dato label="Banco" valor={e.banco} /><Dato label="Cuenta" valor={e.cuenta_bancaria} /></Bloque>
      <Bloque titulo="Familia y escolaridad">
        <Dato label="Estado civil" valor={e.estado_civil} /><Dato label="Escolaridad" valor={e.escolaridad} /><Dato label="Dependientes" valor={e.dependientes} />
      </Bloque>
      <Bloque titulo="Salud y tallas">
        <Dato label="Tipo de sangre" valor={e.tipo_sangre} /><Dato label="Peso / altura" valor={[e.peso && `${e.peso} kg`, e.altura && `${e.altura} m`].filter(Boolean).join(' · ')} />
        <Dato label="Enfermedades crónicas" valor={e.enfermedades_cronicas} /><Dato label="Alergias" valor={e.alergias} /><Dato label="Medicamentos" valor={e.medicamentos} />
        <Dato label="Camisa / pantalón / zapatos" valor={[e.talla_camisa, e.talla_pantalon, e.numero_zapatos].filter(Boolean).join(' · ')} />
      </Bloque>
      <Bloque titulo="Perfil">
        <Dato label="Experiencia laboral" valor={e.experiencia_laboral} /><Dato label="Habilidades" valor={e.habilidades} />
        <Dato label="Motivación" valor={e.motivacion} /><Dato label="Fortalezas" valor={e.fortalezas} />
        <Dato label="Debilidades" valor={e.debilidades} /><Dato label="Referencias" valor={e.referencias} /><Dato label="Notas" valor={e.notas} />
      </Bloque>
    </div>
  )
}

function ResumenVacaciones({ v }) {
  if (!v) return null
  if (!v.derecho) {
    return <p className="rounded-xl border border-border bg-card p-3 text-sm text-text-secondary">🏖️ Aún no cumple 1 año de antigüedad{v.proximo_aniversario && ` — generará vacaciones el ${formatFecha(v.proximo_aniversario)}`}.</p>
  }
  return (
    <div className="rounded-xl border border-border bg-card p-3 text-sm">
      <p className="text-text">🏖️ Vacaciones del periodo (desde {formatFecha(v.periodo_inicio)}): <b className="text-highlight">{Number(v.disponibles)} disponibles</b> de {v.derecho} · {Number(v.tomados)} tomados</p>
      <p className="mt-1 text-xs text-text-secondary">Según LFT (reforma 2023). Prima vacacional 25% = {v.prima_vacacional_dias} días de salario. Próximo periodo: {formatFecha(v.proximo_aniversario)}.</p>
    </div>
  )
}

export default function FichaEmpleado({ empleadoId, onVolver, onCambio }) {
  const { showToast } = useToast()
  const confirm = useConfirm()
  const [e, setE] = useState(null)
  const [tab, setTab] = useState('datos')
  const [editando, setEditando] = useState(false)

  const cargar = useCallback(async () => {
    const { data } = await getEmpleado(empleadoId)
    setE(data)
  }, [empleadoId])
  useEffect(() => { cargar() }, [cargar])

  if (!e) return <p className="text-center text-sm text-text-secondary">Cargando expediente…</p>

  const refrescar = () => { cargar(); onCambio?.() }

  const darDeBaja = async () => {
    const motivo = window.prompt('Motivo de la baja (renuncia, despido, fin de contrato…):')
    if (motivo === null) return
    const ok = await confirm({ titulo: `¿Dar de baja a ${e.nombre}?`, mensaje: 'Se conserva todo su expediente. Puedes reactivarlo después.', confirmText: 'Sí, dar de baja', cancelText: 'Cancelar', variante: 'peligro' })
    if (!ok) return
    try { await bajaEmpleado(e.id, { motivo_baja: motivo }); showToast('Empleado dado de baja', 'alerta'); refrescar() } catch (err) { showToast(mensajeError(err, 'No se pudo dar de baja.'), 'error') }
  }
  const reactivar = async () => {
    try { await reactivarEmpleado(e.id); showToast('✅ Empleado reactivado', 'exito'); refrescar() } catch (err) { showToast(mensajeError(err, 'No se pudo reactivar.'), 'error') }
  }
  const eliminar = async () => {
    const ok = await confirm({ titulo: `¿Eliminar a ${e.nombre}?`, mensaje: 'Se borra todo su expediente y no se puede deshacer. Si solo se fue, mejor dalo de baja.', confirmText: 'Sí, eliminar', cancelText: 'Cancelar', variante: 'peligro' })
    if (!ok) return
    try { await deleteEmpleado(e.id); showToast('Empleado eliminado', 'alerta'); onCambio?.(); onVolver() } catch (err) { showToast(mensajeError(err, 'No se pudo eliminar.'), 'error') }
  }

  if (editando) {
    return <FormularioEmpleado empleado={e} onCancelar={() => setEditando(false)} onGuardado={() => { setEditando(false); refrescar() }} />
  }

  const activo = e.estatus === 'activo'
  return (
    <div className="flex flex-col gap-4">
      <button type="button" onClick={onVolver} className="self-start text-sm text-text-secondary hover:text-text">← Plantilla</button>
      <div className="rounded-2xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold text-text">{e.nombre}</h2>
            <p className="text-sm text-text-secondary">{[e.puesto, e.area].filter(Boolean).join(' · ') || 'Sin puesto asignado'}</p>
            <p className="mt-1 text-xs text-text-secondary">
              {e.antiguedad_anios != null && `${e.antiguedad_anios} año(s) de antigüedad`}{e.edad != null && ` · ${e.edad} años`}
            </p>
          </div>
          <span className={`rounded-full border px-3 py-1 text-xs ${activo ? 'border-highlight text-highlight' : 'border-error text-error'}`}>{e.estatus_display}</span>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => setEditando(true)} className={`${btnSecundario} py-2 text-sm`}>✏️ Editar expediente</button>
          {activo ? <button type="button" onClick={darDeBaja} className={`${btnSecundario} py-2 text-sm hover:!border-error hover:!text-error`}>Dar de baja</button>
            : <button type="button" onClick={reactivar} className={`${btnSecundario} py-2 text-sm`}>Reactivar</button>}
          <button type="button" onClick={eliminar} className={`${btnSecundario} py-2 text-sm hover:!border-error hover:!text-error`}>Eliminar</button>
        </div>
      </div>

      <div className="flex gap-2 overflow-x-auto pb-1">
        {SUBTABS.map(([val, label]) => (
          <button key={val} type="button" onClick={() => setTab(val)}
            className={`shrink-0 rounded-full border px-4 py-2 text-sm font-semibold transition ${tab === val ? 'border-highlight bg-highlight/10 text-highlight' : 'border-border text-text-secondary hover:border-accent hover:text-text'}`}>{label}</button>
        ))}
      </div>

      {tab === 'datos' && <Datos e={e} />}
      {tab === 'familia' && (
        <SeccionCRUD recurso="familiares" empleadoId={e.id} titulo="Agregar familiar o contacto" vacio="Sin familiares ni contactos registrados."
          campos={[
            { name: 'tipo', label: 'Tipo', type: 'select', options: TIPOS_FAMILIAR, required: true },
            { name: 'nombre', label: 'Nombre completo', type: 'text', required: true },
            { name: 'parentesco', label: 'Parentesco', type: 'text' }, { name: 'edad', label: 'Edad', type: 'number' },
            { name: 'telefono', label: 'Teléfono', type: 'tel' }, { name: 'domicilio', label: 'Domicilio', type: 'text' },
            { name: 'porcentaje_beneficio', label: '% como beneficiario', type: 'number' }, { name: 'notas', label: 'Notas', type: 'text' },
          ]}
          renderItem={(f) => (<><p className="font-semibold">{f.nombre}</p><p className="text-text-secondary">{f.tipo_display}{f.parentesco && ` · ${f.parentesco}`}{f.edad != null && ` · ${f.edad} años`}</p>{f.telefono && <p>📞 {f.telefono}</p>}{f.domicilio && <p>🏠 {f.domicilio}</p>}</>)} />
      )}
      {tab === 'documentos' && (
        <SeccionCRUD recurso="documentos" empleadoId={e.id} titulo="Subir documento" vacio="Sin documentos. Sube contrato, INE, CURP, etc."
          campos={[
            { name: 'tipo', label: 'Tipo de documento', type: 'select', options: TIPOS_DOCUMENTO, required: true },
            { name: 'descripcion', label: 'Descripción', type: 'text' }, { name: 'archivo', label: 'Archivo (PDF o foto)', type: 'file' },
            { name: 'fecha_documento', label: 'Fecha del documento', type: 'date' }, { name: 'fecha_vencimiento', label: 'Vence el (genera alerta)', type: 'date' },
          ]}
          archivoUrl={(d) => d.archivo_url}
          renderItem={(d) => (<><p className="font-semibold">{d.tipo_display}</p>{d.descripcion && <p>{d.descripcion}</p>}<p className="text-text-secondary">{d.fecha_documento && `Fecha ${formatFecha(d.fecha_documento)}`}{d.fecha_vencimiento && ` · Vence ${formatFecha(d.fecha_vencimiento)}`}</p></>)} />
      )}
      {tab === 'vacaciones' && (
        <div className="flex flex-col gap-3">
          <ResumenVacaciones v={e.vacaciones} />
          <Vacaciones empleadoId={e.id} onCambio={refrescar} />
        </div>
      )}
      {tab === 'incidencias' && (
        <div className="flex flex-col gap-3">
          <SeccionCRUD recurso="incidencias" empleadoId={e.id} titulo="Registrar incidencia" vacio="Sin incidencias registradas." onCambio={refrescar}
            campos={[
              { name: 'tipo', label: 'Tipo', type: 'select', options: TIPOS_INCIDENCIA.filter((t) => t.value !== 'vacaciones'), required: true },
              { name: 'fecha_inicio', label: 'Fecha de inicio', type: 'date', required: true }, { name: 'fecha_fin', label: 'Fecha final', type: 'date' },
              { name: 'dias', label: 'Días', type: 'number', required: true, default: 1 },
              { name: 'con_goce_sueldo', label: 'Con goce de sueldo', type: 'checkbox', default: true },
              { name: 'descripcion', label: 'Descripción / motivo', type: 'text' }, { name: 'archivo', label: 'Comprobante (incapacidad, acta…)', type: 'file' },
            ]}
            archivoUrl={(i) => i.archivo_url}
            renderItem={(i) => (<><p className="font-semibold">{ICONO_INCIDENCIA[i.tipo]} {i.tipo_display} · {Number(i.dias)} día(s)</p><p className="text-text-secondary">{formatFecha(i.fecha_inicio)}{i.fecha_fin && ` → ${formatFecha(i.fecha_fin)}`}{!i.con_goce_sueldo && ' · sin goce de sueldo'}</p>{i.descripcion && <p>{i.descripcion}</p>}</>)} />
        </div>
      )}
      {tab === 'capacitacion' && (
        <SeccionCRUD recurso="capacitaciones" empleadoId={e.id} titulo="Registrar capacitación" vacio="Sin capacitaciones registradas."
          campos={[
            { name: 'nombre', label: 'Curso / capacitación', type: 'text', required: true }, { name: 'institucion', label: 'Institución', type: 'text' },
            { name: 'fecha', label: 'Fecha', type: 'date', required: true }, { name: 'horas', label: 'Horas', type: 'number' },
            { name: 'fecha_vencimiento', label: 'Vigencia hasta (genera alerta)', type: 'date' }, { name: 'constancia', label: 'Constancia', type: 'file' },
            { name: 'notas', label: 'Notas', type: 'text' },
          ]}
          archivoUrl={(c) => c.constancia_url}
          renderItem={(c) => (<><p className="font-semibold">{c.nombre}</p><p className="text-text-secondary">{formatFecha(c.fecha)}{c.horas && ` · ${c.horas} h`}{c.institucion && ` · ${c.institucion}`}{c.fecha_vencimiento && ` · vigente hasta ${formatFecha(c.fecha_vencimiento)}`}</p></>)} />
      )}
      {tab === 'equipo' && (
        <SeccionCRUD recurso="equipo" empleadoId={e.id} titulo="Registrar entrega" vacio="Sin equipo entregado (uniforme, EPP, herramienta, radio…)."
          campos={[
            { name: 'descripcion', label: 'Equipo / uniforme / herramienta', type: 'text', required: true }, { name: 'cantidad', label: 'Cantidad', type: 'number', default: 1, required: true },
            { name: 'fecha_entrega', label: 'Fecha de entrega', type: 'date', required: true }, { name: 'fecha_devolucion', label: 'Fecha de devolución', type: 'date' },
            { name: 'notas', label: 'Notas', type: 'text' },
          ]}
          renderItem={(q) => (<><p className="font-semibold">{q.cantidad} × {q.descripcion}</p><p className="text-text-secondary">Entregado {formatFecha(q.fecha_entrega)}{q.fecha_devolucion ? ` · devuelto ${formatFecha(q.fecha_devolucion)}` : ' · en su poder'}</p></>)} />
      )}
      {tab === 'prestamos' && <PrestamosEmpleado empleadoId={e.id} empleadoActivo={activo} onCambio={onCambio} />}
    </div>
  )
}
