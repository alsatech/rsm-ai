import { Navigate, Route, Routes } from 'react-router-dom'

import ProtectedRoute from './components/ProtectedRoute'
import Dashboard from './pages/Dashboard'
import Facturacion from './pages/Facturacion'
import Flota from './pages/Flota'
import Ganado from './pages/Ganado'
import Hidraulica from './pages/Hidraulica'
import Inventario from './pages/Inventario'
import Login from './pages/Login'
import Minuta from './pages/Minuta'
import Personal from './pages/Personal'
import Pendientes from './pages/Pendientes'
import Proveedores from './pages/Proveedores'
import Proyectos from './pages/Proyectos'

function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <Dashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hidraulica"
        element={
          <ProtectedRoute roles={['campo', 'administrador', 'superadmin']}>
            <Hidraulica />
          </ProtectedRoute>
        }
      />
      <Route
        path="/pendientes"
        element={
          <ProtectedRoute roles={['campo', 'administrador', 'superadmin']}>
            <Pendientes />
          </ProtectedRoute>
        }
      />
      <Route
        path="/ganado"
        element={
          <ProtectedRoute roles={['campo', 'administrador', 'superadmin']}>
            <Ganado />
          </ProtectedRoute>
        }
      />
      <Route
        path="/flota"
        element={
          <ProtectedRoute roles={['campo', 'operaciones', 'administrador', 'superadmin']}>
            <Flota />
          </ProtectedRoute>
        }
      />
      <Route
        path="/inventario"
        element={
          <ProtectedRoute roles={['campo', 'inventario', 'operaciones', 'administrador', 'superadmin']}>
            <Inventario />
          </ProtectedRoute>
        }
      />
      <Route
        path="/proyectos"
        element={
          <ProtectedRoute roles={['operaciones', 'administrador', 'superadmin']}>
            <Proyectos />
          </ProtectedRoute>
        }
      />
      <Route
        path="/proveedores"
        element={
          <ProtectedRoute roles={['operaciones', 'inventario', 'administrador', 'superadmin']}>
            <Proveedores />
          </ProtectedRoute>
        }
      />
      <Route
        path="/facturacion"
        element={
          <ProtectedRoute roles={['administrador', 'superadmin']}>
            <Facturacion />
          </ProtectedRoute>
        }
      />
      <Route
        path="/personal"
        element={
          <ProtectedRoute roles={['administrador', 'superadmin']}>
            <Personal />
          </ProtectedRoute>
        }
      />
      <Route
        path="/minuta"
        element={
          <ProtectedRoute roles={['administrador', 'superadmin']}>
            <Minuta />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}

export default App
