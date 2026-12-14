import { useState } from 'react'
import { Link } from 'react-router-dom'

import ListaEmpleados from './components/ListaEmpleados'
import Descuentos from './components/Descuentos'
import Raya from './components/Raya'
import Vacaciones from './components/Vacaciones'
import ResumenRH from './components/ResumenRH'

const TABS = [
  { value: 'resumen', label: 'Resumen' },
  { value: 'plantilla', label: 'Plantilla' },
  { value: 'vacaciones', label: 'Vacaciones' },
  { value: 'raya', label: 'Raya semanal' },
  { value: 'prestamos', label: 'Préstamos' },
]

export default function Personal() {
  const [tab, setTab] = useState('resumen')
  const [abrir, setAbrir] = useState(null)
  const [version, setVersion] = useState(0)

  const abrirEmpleado = (id) => { setAbrir(id); setTab('plantilla') }

  return (
    <div className="min-h-svh bg-bg pb-10">
      <header className="sticky top-0 z-10 border-b border-border bg-bg">
        <div className="flex items-center gap-3 px-4 py-4">
          <Link to="/dashboard" className="flex h-10 w-10 items-center justify-center rounded-full border border-border text-text-secondary hover:border-accent hover:text-text">←</Link>
          <div>
            <h1 className="font-bold text-highlight">👤 Recursos Humanos</h1>
            <p className="text-xs text-text-secondary">Expedientes, vacaciones, raya semanal y préstamos</p>
          </div>
        </div>
        <div className="flex gap-2 overflow-x-auto px-4 pb-3">
          {TABS.map((t) => (
            <button key={t.value} type="button" onClick={() => { setAbrir(null); setTab(t.value) }}
              className={`shrink-0 rounded-full border px-4 py-2 text-sm font-semibold transition ${tab === t.value ? 'border-highlight bg-highlight/10 text-highlight' : 'border-border text-text-secondary hover:border-accent hover:text-text'}`}>
              {t.label}
            </button>
          ))}
        </div>
      </header>
      <div className="px-4 py-5">
        {tab === 'resumen' && <ResumenRH key={version} onAbrirEmpleado={abrirEmpleado} />}
        {tab === 'plantilla' && <ListaEmpleados key={abrir ?? 'lista'} empleadoInicial={abrir} onCambio={() => setVersion((v) => v + 1)} />}
        {tab === 'vacaciones' && <Vacaciones onCambio={() => setVersion((v) => v + 1)} />}
        {tab === 'raya' && <Raya onCambio={() => setVersion((v) => v + 1)} />}
        {tab === 'prestamos' && <Descuentos version={version} />}
      </div>
    </div>
  )
}
