import { Fragment, useState } from 'react'

import { createEmpleado, mensajeError, updateEmpleado } from '../../../api/personal'
import { useToast } from '../../../hooks/useToast'
import { btnPrimario, btnSecundario, inputClass } from '../constants'

// Secciones y orden del "Anexo 1 — Formato de alta de empleado" que usa la reserva.
const GRUPOS = [
  { titulo: 'Generales', campos: [
    { n: 'nombre', l: 'Nombre completo', req: true }, { n: 'fecha_ingreso', l: 'Fecha de ingreso', t: 'date' },
    { n: 'fecha_nacimiento', l: 'Fecha de nacimiento', t: 'date' }, { n: 'lugar_nacimiento', l: 'Lugar de nacimiento' },
    { n: 'ine', l: 'INE' }, { n: 'curp', l: 'CURP' }, { n: 'nss', l: 'Número de seguro social (IMSS)' },
    { n: 'telefono', l: 'Teléfono fijo / celular', t: 'tel' }, { n: 'usa_whatsapp', l: 'Usa WhatsApp', t: 'bool' },
    { n: 'escolaridad', l: 'Escolaridad' }, { n: 'estado_civil', l: 'Estado civil' }, { n: 'dependientes', l: 'Personas que dependen de usted' },
  ] },
  { titulo: 'Domicilio personal', campos: [
    { n: 'calle', l: 'Calle y número' }, { n: 'colonia', l: 'Colonia' }, { n: 'cp', l: 'Código postal' }, { n: 'ciudad', l: 'Ciudad' },
    { n: 'vivienda', l: 'Domicilio propio / renta', t: 'select', o: [['propia', 'Propio'], ['renta', 'Renta'], ['familiar', 'Familiar / prestado'], ['otra', 'Otro']] },
    { n: 'vivienda_detalle', l: 'Detalle de vivienda' },
  ] },
  { titulo: 'Datos bancarios', campos: [{ n: 'banco', l: 'Banco' }, { n: 'cuenta_bancaria', l: 'Núm. de cuenta bancaria / CLABE' }] },
  { titulo: 'Otros', campos: [
    { n: 'altura', l: 'Altura (m)', t: 'number' }, { n: 'peso', l: 'Peso (kg)', t: 'number' },
    { n: 'talla_camisa', l: 'Talla de blusa / camisa' }, { n: 'talla_pantalon', l: 'Talla de pantalón' }, { n: 'numero_zapatos', l: 'Zapatos' },
    { n: 'enfermedades_cronicas', l: 'Enfermedades crónicas' }, { n: 'alergias', l: 'Alergias' }, { n: 'medicamentos', l: 'Medicamentos que toma' },
    { n: 'experiencia_laboral', l: 'Experiencia laboral', t: 'area' }, { n: 'habilidades', l: 'Habilidades relevantes', t: 'area' },
    { n: 'motivacion', l: 'Motivación para el trabajo', t: 'area' }, { n: 'fortalezas', l: 'Fortalezas', t: 'area' },
    { n: 'debilidades', l: 'Debilidades', t: 'area' }, { n: 'expectativas_salariales', l: 'Expectativas salariales' },
    { n: 'referencias', l: 'Referencias (nombre y celular / teléfono)', t: 'area' },
  ] },
  { titulo: 'Uso interno de RH', campos: [
    { n: 'puesto', l: 'Puesto' }, { n: 'area', l: 'Área' }, { n: 'sueldo_semanal', l: 'Sueldo semanal ($)', t: 'number' },
    { n: 'fecha_ingreso_imss', l: 'Fecha de ingreso IMSS', t: 'date' }, { n: 'alta_imss_ac', l: 'Alta IMSS por la AC', t: 'date' },
    { n: 'credito_infonavit', l: 'Crédito Infonavit' }, { n: 'rfc', l: 'RFC' }, { n: 'tipo_sangre', l: 'Tipo de sangre' },
    { n: 'notas', l: 'Notas internas', t: 'area' },
  ] },
]

// Familiares y contactos que el Anexo 1 pide al dar de alta.
const BLOQUES_FAMILIA = [
  { tipo: 'conyuge', titulo: 'Cónyuge', campos: [{ n: 'nombre', l: 'Nombre del cónyuge' }] },
  { tipo: 'hijo', titulo: 'Hijos', agregar: '+ Agregar hijo(a)', campos: [{ n: 'nombre', l: 'Nombre' }, { n: 'edad', l: 'Edad', t: 'number' }] },
  { tipo: 'beneficiario', titulo: 'Beneficiario', agregar: '+ Agregar beneficiario', campos: [
    { n: 'nombre', l: 'Nombre del beneficiario' }, { n: 'domicilio', l: 'Domicilio' }, { n: 'parentesco', l: 'Parentesco' },
  ] },
  { tipo: 'emergencia', titulo: 'Contacto en caso de emergencia', agregar: '+ Agregar contacto', campos: [
    { n: 'nombre', l: 'Nombre de la persona a contactar' }, { n: 'domicilio', l: 'Domicilio' }, { n: 'telefono', l: 'Teléfono', t: 'tel' },
  ] },
]

const tieneDatos = (f) => ['nombre', 'parentesco', 'edad', 'telefono', 'domicilio'].some((k) => String(f[k] ?? '').trim())

export default function FormularioEmpleado({ empleado, onCancelar, onGuardado }) {
  const { showToast } = useToast()
  const [v, setV] = useState(() => {
    const init = {}
    GRUPOS.forEach((g) => g.campos.forEach((c) => { init[c.n] = empleado?.[c.n] ?? (c.t === 'bool' ? null : '') }))
    return init
  })
  const [guardando, setGuardando] = useState(false)
  const set = (n, val) => setV((p) => ({ ...p, [n]: val }))
  const [familia, setFamilia] = useState(() => Object.fromEntries(BLOQUES_FAMILIA.map((b) => [b.tipo, [{}]])))
  const setFam = (tipo, i, n, val) => setFamilia((p) => ({ ...p, [tipo]: p[tipo].map((f, j) => (j === i ? { ...f, [n]: val } : f)) }))
  const agregarFam = (tipo) => setFamilia((p) => ({ ...p, [tipo]: [...p[tipo], {}] }))

  const guardar = async () => {
    // Las filas vacías se ignoran; una fila con datos pero sin nombre se avisa para no perderla.
    const filas = empleado ? [] : BLOQUES_FAMILIA.flatMap((b) => familia[b.tipo].map((f) => ({ ...f, tipo: b.tipo, titulo: b.titulo })))
      .filter((f) => tieneDatos(f))
    const sinNombre = filas.find((f) => !f.nombre?.trim())
    if (sinNombre) {
      showToast(`Falta el nombre en "${sinNombre.titulo}".`, 'error')
      return
    }
    setGuardando(true)
    try {
      const payload = {}
      GRUPOS.forEach((g) => g.campos.forEach((c) => {
        const val = v[c.n]
        // Los campos de fecha/número vacíos van como null; el texto vacío se manda como ''.
        payload[c.n] = val === '' && ['date', 'number'].includes(c.t) ? null : val
      }))
      if (filas.length) {
        payload.familiares = filas.map(({ titulo, edad, ...f }) => ({ ...f, edad: edad === '' || edad === undefined ? null : Number(edad) }))
      }
      const { data } = empleado ? await updateEmpleado(empleado.id, payload) : await createEmpleado(payload)
      showToast('✅ Expediente guardado', 'exito')
      onGuardado(data)
    } catch (err) {
      showToast(mensajeError(err, 'No se pudo guardar el expediente.'), 'error')
    } finally {
      setGuardando(false)
    }
  }

  const renderFamilia = (b) => (
    <section key={b.tipo} className="rounded-2xl border border-border bg-card p-4">
      <h3 className="mb-3 font-bold text-highlight">{b.titulo}</h3>
      <div className="flex flex-col gap-4">
        {familia[b.tipo].map((fila, i) => (
          <div key={i} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {b.campos.map((c) => (
              <div key={c.n}>
                <label className="mb-1 block text-sm font-medium text-text-secondary">{c.l}</label>
                <input type={c.t ?? 'text'} min={c.t === 'number' ? 0 : undefined} value={fila[c.n] ?? ''} onChange={(e) => setFam(b.tipo, i, c.n, e.target.value)} className={inputClass} />
              </div>
            ))}
          </div>
        ))}
        {b.agregar && (
          <button type="button" onClick={() => agregarFam(b.tipo)} style={{ minHeight: '48px' }} className={btnSecundario}>{b.agregar}</button>
        )}
      </div>
    </section>
  )

  return (
    <div className="flex flex-col gap-5">
      {GRUPOS.map((g) => (
        <Fragment key={g.titulo}>
        <section className="rounded-2xl border border-border bg-card p-4">
          <h3 className="mb-3 font-bold text-highlight">{g.titulo}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {g.campos.map((c) => (
              <div key={c.n} className={c.t === 'area' ? 'sm:col-span-2' : ''}>
                <label className="mb-1 block text-sm font-medium text-text-secondary">{c.l}{c.req && ' *'}</label>
                {c.t === 'area' ? (
                  <textarea rows={3} value={v[c.n]} onChange={(e) => set(c.n, e.target.value)} className={inputClass} />
                ) : c.t === 'select' ? (
                  <select value={v[c.n]} onChange={(e) => set(c.n, e.target.value)} className={inputClass}>
                    <option value="">—</option>
                    {c.o.map(([val, lab]) => <option key={val} value={val}>{lab}</option>)}
                  </select>
                ) : c.t === 'bool' ? (
                  <select value={v[c.n] === null ? '' : String(v[c.n])} onChange={(e) => set(c.n, e.target.value === '' ? null : e.target.value === 'true')} className={inputClass}>
                    <option value="">—</option><option value="true">Sí</option><option value="false">No</option>
                  </select>
                ) : (
                  <input type={c.t ?? 'text'} step={c.t === 'number' ? 'any' : undefined} value={v[c.n] ?? ''} onChange={(e) => set(c.n, e.target.value)} className={inputClass} />
                )}
              </div>
            ))}
          </div>
        </section>
        {!empleado && g.titulo === 'Generales' && BLOQUES_FAMILIA.filter((b) => ['conyuge', 'hijo', 'beneficiario'].includes(b.tipo)).map(renderFamilia)}
        {!empleado && g.titulo === 'Domicilio personal' && BLOQUES_FAMILIA.filter((b) => b.tipo === 'emergencia').map(renderFamilia)}
        </Fragment>
      ))}
      <div className="flex gap-3">
        <button type="button" onClick={guardar} disabled={guardando || !v.nombre.trim()} style={{ minHeight: '56px' }} className={`${btnPrimario} flex-1`}>
          {guardando ? 'Guardando…' : 'Guardar expediente'}
        </button>
        <button type="button" onClick={onCancelar} style={{ minHeight: '56px' }} className={btnSecundario}>Cancelar</button>
      </div>
    </div>
  )
}
