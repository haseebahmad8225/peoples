import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  apiFetch,
  clearStoredTokens,
  getStoredTokens,
  setStoredTokens,
  type TokenResponse,
  type UserSummary,
} from '../api/client'

interface AuthContextValue {
  user: UserSummary | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  register: (payload: { email: string; password: string; first_name: string; last_name: string }) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<UserSummary | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const { access } = getStoredTokens()
    if (!access) {
      setLoading(false)
      return
    }
    apiFetch<UserSummary>('/auth/me')
      .then(setUser)
      .catch(() => {
        clearStoredTokens()
        setUser(null)
      })
      .finally(() => setLoading(false))
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    queryClient.clear()
    const res = await apiFetch<TokenResponse>(
      '/auth/login',
      { method: 'POST', body: JSON.stringify({ email, password }) },
      false,
    )
    setStoredTokens(res.access_token, res.refresh_token)
    setUser(res.user)
  }, [queryClient])

  const register = useCallback(
    async (payload: { email: string; password: string; first_name: string; last_name: string }) => {
      queryClient.clear()
      const res = await apiFetch<TokenResponse>(
        '/auth/register',
        { method: 'POST', body: JSON.stringify({ ...payload, system_role: 'candidate' }) },
        false,
      )
      setStoredTokens(res.access_token, res.refresh_token)
      setUser(res.user)
    },
    [queryClient],
  )

  const logout = useCallback(async () => {
    const { refresh } = getStoredTokens()
    if (refresh) {
      try {
        await apiFetch('/auth/logout', { method: 'POST', body: JSON.stringify({ refresh_token: refresh }) }, false)
      } catch {
        // ignore logout network errors
      }
    }
    clearStoredTokens()
    queryClient.clear()
    setUser(null)
  }, [queryClient])

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
