import { Component, lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useMe } from './api/queries'
import { AppShell } from './components/AppShell'
import { Spinner } from './components/ui'
import Landing from './pages/Landing'
import Login from './pages/Login'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const NewScreening = lazy(() => import('./pages/NewScreening'))
const Results = lazy(() => import('./pages/Results'))
const ReviewQueue = lazy(() => import('./pages/ReviewQueue'))
const Patients = lazy(() => import('./pages/Patients'))
const PatientHistory = lazy(() => import('./pages/PatientHistory'))
const Analytics = lazy(() => import('./pages/Analytics'))
const Batch = lazy(() => import('./pages/Batch'))
const Model = lazy(() => import('./pages/Model'))
const Settings = lazy(() => import('./pages/Settings'))

class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="max-w-lg mx-auto my-20 px-6">
        <h1 className="text-h1">This page failed to load</h1>
        <p className="text-ink-2 mt-2">{this.state.error.message}</p>
        <button className="mt-6 h-10 px-4 rounded-sm bg-accent text-white font-semibold" onClick={() => location.reload()}>Reload page</button>
      </div>
    )
  }
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMe()
  const loc = useLocation()
  if (isLoading) return <Spinner label="Checking your session" />
  if (!me) return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  return children
}

export default function App() {
  return (
    <BrowserRouter>
      <Boundary>
        <Suspense fallback={<Spinner label="Loading" />}>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<Login />} />
            <Route path="/app" element={<RequireAuth><AppShell /></RequireAuth>}>
              <Route index element={<Dashboard />} />
              <Route path="screen" element={<NewScreening />} />
              <Route path="screenings/:id" element={<Results />} />
              <Route path="review" element={<ReviewQueue />} />
              <Route path="patients" element={<Patients />} />
              <Route path="patients/:id" element={<PatientHistory />} />
              <Route path="analytics" element={<Analytics />} />
              <Route path="batch" element={<Batch />} />
              <Route path="batch/:id" element={<Batch />} />
              <Route path="model" element={<Model />} />
              <Route path="settings" element={<Settings />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </Boundary>
    </BrowserRouter>
  )
}
