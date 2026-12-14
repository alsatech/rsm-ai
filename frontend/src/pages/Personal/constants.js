export { formatFecha, formatMoneda } from '../Facturacion/constants'

export const inputClass =
  'w-full rounded-lg border border-border bg-bg px-4 py-3 text-base text-text outline-none focus:border-highlight'
export const btnPrimario =
  'rounded-xl bg-accent px-5 text-base font-bold text-highlight transition hover:opacity-90 disabled:opacity-40'
export const btnSecundario =
  'rounded-xl border border-border px-5 text-base text-text-secondary transition hover:border-accent hover:text-text'

export const TIPOS_FAMILIAR = [
  { value: 'conyuge', label: 'Cónyuge / pareja' },
  { value: 'hijo', label: 'Hijo(a)' },
  { value: 'emergencia', label: 'Contacto de emergencia' },
  { value: 'beneficiario', label: 'Beneficiario' },
  { value: 'otro', label: 'Otro' },
]

export const TIPOS_DOCUMENTO = [
  { value: 'contrato', label: 'Contrato' },
  { value: 'ine', label: 'INE' },
  { value: 'curp', label: 'CURP' },
  { value: 'rfc', label: 'Constancia fiscal (RFC)' },
  { value: 'acta_nacimiento', label: 'Acta de nacimiento' },
  { value: 'comprobante_domicilio', label: 'Comprobante de domicilio' },
  { value: 'imss', label: 'Alta / constancia IMSS' },
  { value: 'cv', label: 'Currículum' },
  { value: 'certificado_medico', label: 'Certificado médico' },
  { value: 'carta_recomendacion', label: 'Carta de recomendación' },
  { value: 'acta_administrativa', label: 'Acta administrativa' },
  { value: 'finiquito', label: 'Finiquito / renuncia' },
  { value: 'otro', label: 'Otro' },
]

export const TIPOS_INCIDENCIA = [
  { value: 'vacaciones', label: 'Vacaciones', icono: '🏖️' },
  { value: 'permiso', label: 'Permiso', icono: '📝' },
  { value: 'falta', label: 'Falta', icono: '❌' },
  { value: 'retardo', label: 'Retardo', icono: '⏰' },
  { value: 'incapacidad', label: 'Incapacidad IMSS', icono: '🏥' },
  { value: 'acta', label: 'Acta administrativa / sanción', icono: '⚠️' },
  { value: 'reconocimiento', label: 'Reconocimiento', icono: '🏅' },
]
export const ICONO_INCIDENCIA = Object.fromEntries(TIPOS_INCIDENCIA.map((t) => [t.value, t.icono]))

export const ESTATUS_PRESTAMO_CLASE = {
  activo: 'border-highlight text-highlight',
  liquidado: 'border-border text-text-secondary',
  cancelado: 'border-error text-error',
}
