import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SnackbarProvider } from 'notistack'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './hooks/auth'
import { ColorModeProvider } from './theme/ColorMode'
import { LangProvider } from './i18n'

// After a new build the old page chunks are gone; an open tab asking for one gets a 404.
// Reload once to pick up the new build (at most once a minute, so a real outage can't loop).
window.addEventListener('vite:preloadError', (e) => {
  const last = Number(sessionStorage.getItem('agentx.reloadAt') ?? 0)
  if (Date.now() - last < 60_000) return
  e.preventDefault()
  sessionStorage.setItem('agentx.reloadAt', String(Date.now()))
  location.reload()
})

// Shows a friendly "AgentX is not running" page instead of a browser error when the server is off (see public/sw.js).
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => {}) })
}

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 10_000 } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ColorModeProvider>
        <SnackbarProvider maxSnack={4} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} autoHideDuration={4000}>
          <BrowserRouter>
            <LangProvider>
              <AuthProvider>
                <App />
              </AuthProvider>
            </LangProvider>
          </BrowserRouter>
        </SnackbarProvider>
      </ColorModeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
