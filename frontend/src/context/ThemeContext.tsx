import React, { createContext, useContext, useEffect, useState } from 'react'

interface ThemeContextValue {
  theme: 'dark' | 'light'
  reducedMotion: boolean
  toggleTheme: () => void
  toggleReducedMotion: () => void
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    return (localStorage.getItem('niyam360_theme') as 'dark' | 'light') || 'dark'
  })
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    return localStorage.getItem('niyam360_reduced_motion') === 'true'
  })

  useEffect(() => {
    const root = document.documentElement
    root.classList.remove('dark', 'light')
    root.classList.add(theme)
    localStorage.setItem('niyam360_theme', theme)
  }, [theme])

  useEffect(() => {
    document.documentElement.setAttribute('data-reduced-motion', String(reducedMotion))
    localStorage.setItem('niyam360_reduced_motion', String(reducedMotion))
  }, [reducedMotion])

  const toggleTheme = () => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
  const toggleReducedMotion = () => setReducedMotion((prev) => !prev)

  return (
    <ThemeContext.Provider value={{ theme, reducedMotion, toggleTheme, toggleReducedMotion }}>
      {children}
    </ThemeContext.Provider>
  )
}

export function useTheme() {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useTheme must be used inside ThemeProvider')
  return ctx
}
