import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, type ReactNode } from 'react'
import { api } from '../api/client'
import type { User } from '../api/types'

interface AuthStatus { needs_setup: boolean; setup_token?: boolean; open?: boolean; user: User | null; assistant_name: string }
interface AuthCtx { status?: AuthStatus; loading: boolean; refresh: () => Promise<unknown>; logout: () => Promise<void> }

const Ctx = createContext<AuthCtx | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['auth'], queryFn: () => api.get<AuthStatus>('/auth/status'), staleTime: 60_000 })
  useEffect(() => {
    const onUnauth = () => qc.invalidateQueries({ queryKey: ['auth'] })
    window.addEventListener('agentx:unauthorized', onUnauth)
    return () => window.removeEventListener('agentx:unauthorized', onUnauth)
  }, [qc])
  const logout = async () => {
    await api.post('/auth/logout')
    qc.clear()
    await q.refetch()
  }
  return <Ctx.Provider value={{ status: q.data, loading: q.isLoading, refresh: q.refetch, logout }}>{children}</Ctx.Provider>
}

export function useAuth(): AuthCtx {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth outside AuthProvider')
  return v
}
