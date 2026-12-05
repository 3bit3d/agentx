import { CssBaseline, ThemeProvider } from '@mui/material'
import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import { buildTheme } from './index'

type Mode = 'light' | 'dark'
const Ctx = createContext<{ mode: Mode; toggle: () => void }>({ mode: 'light', toggle: () => {} })

export function ColorModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(() => (localStorage.getItem('agentx.mode') as Mode) || 'light')
  const theme = useMemo(() => buildTheme(mode), [mode])
  const toggle = () => setMode((m) => {
    const next = m === 'light' ? 'dark' : 'light'
    localStorage.setItem('agentx.mode', next)
    return next
  })
  return (
    <Ctx.Provider value={{ mode, toggle }}>
      <ThemeProvider theme={theme}><CssBaseline />{children}</ThemeProvider>
    </Ctx.Provider>
  )
}

export const useColorMode = () => useContext(Ctx)
