import { Box, CircularProgress } from '@mui/material'
import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './hooks/auth'
import MainLayout from './layout/MainLayout'
import Login from './pages/Login'

// Pages are split so the Three.js sphere and charts load only when opened.
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Chat = lazy(() => import('./pages/Chat'))
const BrainSphere = lazy(() => import('./pages/BrainSphere'))
const Files = lazy(() => import('./pages/Files'))
const MemoryPage = lazy(() => import('./pages/Memory'))
const Agents = lazy(() => import('./pages/Agents'))
const Teams = lazy(() => import('./pages/Teams'))
const Inbox = lazy(() => import('./pages/Inbox'))
const Chatbots = lazy(() => import('./pages/Chatbots'))
const Customers = lazy(() => import('./pages/Customers'))
const Skills = lazy(() => import('./pages/Skills'))
const Tools = lazy(() => import('./pages/Tools'))
const Terminal = lazy(() => import('./pages/Terminal'))
const Code = lazy(() => import('./pages/Code'))
const Tasks = lazy(() => import('./pages/Tasks'))
const Integrations = lazy(() => import('./pages/Integrations'))
const Connections = lazy(() => import('./pages/Connections'))
const Channels = lazy(() => import('./pages/Channels'))
const Models = lazy(() => import('./pages/Models'))
const Usage = lazy(() => import('./pages/Usage'))
const Settings = lazy(() => import('./pages/Settings'))
const Account = lazy(() => import('./pages/Account'))
const SharePage = lazy(() => import('./pages/SharePage'))
const Improve = lazy(() => import('./pages/Improve'))

const Loading = () => (
  <Box sx={{ display: 'grid', placeItems: 'center', height: '60vh' }}><CircularProgress size={28} /></Box>
)

export default function App() {
  const { pathname } = useLocation()
  if (pathname.startsWith('/s/')) { // a share link: open to anyone, logged in or not
    return <Routes><Route path="/s/:token" element={<Suspense fallback={<Loading />}><SharePage /></Suspense>} /></Routes>
  }
  return <Private />
}

function Private() {
  const { status, loading } = useAuth()
  if (loading) return <Loading />
  if (!status?.user) {
    return (
      <Routes>
        <Route path="*" element={<Login needsSetup={!!status?.needs_setup} needsToken={!!status?.setup_token} />} />
      </Routes>
    )
  }
  return (
    <Routes>
      <Route element={<MainLayout />}>
        {[
          ['/', Dashboard], ['/chat', Chat], ['/chat/:sessionId', Chat], ['/brain', BrainSphere], ['/files', Files],
          ['/memory', MemoryPage], ['/agents', Agents], ['/teams', Teams], ['/inbox', Inbox], ['/chatbots', Chatbots], ['/customers', Customers], ['/skills', Skills], ['/improve', Improve], ['/tools', Tools], ['/terminal', Terminal], ['/code', Code], ['/code/:projectId', Code],
          ['/tasks', Tasks], ['/integrations', Integrations], ['/connections', Connections], ['/channels', Channels],
          ['/models', Models], ['/usage', Usage], ['/settings', Settings], ['/account', Account],
        ].map(([path, Page]) => {
          const C = Page as React.ComponentType
          return <Route key={path as string} path={path as string} element={<Suspense fallback={<Loading />}><C /></Suspense>} />
        })}
        <Route path="/login" element={<Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
