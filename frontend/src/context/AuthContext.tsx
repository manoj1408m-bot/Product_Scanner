import React, { createContext, useContext, useEffect, useState } from 'react'
import { api, getStoredToken, setStoredToken } from '@/lib/api'

export type UserRole = 'consumer' | 'inspector' | 'manufacturer' | 'admin'

export interface AuthUser {
  id: number
  email: string
  full_name: string
  role: UserRole
  organization?: string | null
  is_active: boolean
  is_demo: boolean
}

interface AuthContextValue {
  user: AuthUser | null
  loading: boolean
  login: (email: string, password: string) => Promise<AuthUser>
  register: (payload: { email: string; full_name: string; password: string; role: string; organization?: string }) => Promise<AuthUser>
  loginDemo: (email: string) => Promise<AuthUser>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const tok = getStoredToken()
    if (!tok) {
      setLoading(false)
      return
    }
    api
      .get<AuthUser>('/api/auth/me')
      .then((u) => setUser(u))
      .catch(() => {
        setStoredToken(null)
        setUser(null)
      })
      .finally(() => setLoading(false))
  }, [])

  const login = async (email: string, password: string) => {
    const res = await api.post<{ access_token: string; user: AuthUser }>('/api/auth/login', { email, password })
    setStoredToken(res.access_token)
    setUser(res.user)
    return res.user
  }

  const register = async (payload: { email: string; full_name: string; password: string; role: string; organization?: string }) => {
    const res = await api.post<{ access_token: string; user: AuthUser }>('/api/auth/register', payload)
    setStoredToken(res.access_token)
    setUser(res.user)
    return res.user
  }

  const loginDemo = async (email: string) => {
    return login(email, 'Demo@1234')
  }

  const logout = () => {
    setStoredToken(null)
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, register, loginDemo, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
