import React, { useEffect, useState } from 'react'
import { Accessibility, Moon, Shield, Sun } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { Badge, Button, Card } from '@/components/ui/primitives'

export const SettingsPage: React.FC = () => {
  const { user } = useAuth()
  const { theme, reducedMotion, toggleTheme, toggleReducedMotion } = useTheme()
  const [users, setUsers] = useState<any[]>([])
  const [auditLogs, setAuditLogs] = useState<any[]>([])

  useEffect(() => {
    if (user?.role === 'admin') {
      api.get<any[]>('/api/admin/users').then(setUsers).catch(() => {})
    }
    if (user?.role === 'admin' || user?.role === 'inspector') {
      api.get<any[]>('/api/admin/audit-logs?limit=20').then(setAuditLogs).catch(() => {})
    }
  }, [user])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Platform Settings & Accessibility</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Manage theme preferences, reduced-motion accessibility, and administrative audit controls.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <Card className="space-y-4">
          <h2 className="font-display text-base font-bold">Display & Accessibility</h2>
          <div className="flex items-center justify-between rounded-lg bg-[var(--bg-secondary)] p-3">
            <div className="flex items-center gap-2 text-xs">
              {theme === 'dark' ? <Moon className="h-4 w-4 text-sky-400" /> : <Sun className="h-4 w-4 text-amber-400" />}
              <span>Interface Theme: <strong className="uppercase">{theme}</strong></span>
            </div>
            <Button size="sm" variant="outline" onClick={toggleTheme}>Switch Theme</Button>
          </div>
          <div className="flex items-center justify-between rounded-lg bg-[var(--bg-secondary)] p-3">
            <div className="flex items-center gap-2 text-xs">
              <Accessibility className="h-4 w-4 text-emerald-400" />
              <span>Reduced Motion (Static 2D Fallbacks): <strong>{reducedMotion ? 'Enabled' : 'Disabled'}</strong></span>
            </div>
            <Button size="sm" variant="outline" onClick={toggleReducedMotion}>
              {reducedMotion ? 'Disable' : 'Enable'}
            </Button>
          </div>
        </Card>

        <Card className="space-y-3">
          <h2 className="font-display text-base font-bold">Active Session & RBAC Profile</h2>
          <div className="space-y-1.5 text-xs">
            <div>Name: <strong>{user?.full_name}</strong></div>
            <div>Email: <span className="font-mono-tech">{user?.email}</span></div>
            <div className="flex items-center gap-2">
              Role: <Badge tone="info">{user?.role.toUpperCase()}</Badge>
              {user?.is_demo && <Badge tone="warning">DEMO ISOLATED</Badge>}
            </div>
          </div>
        </Card>
      </div>

      {user?.role === 'admin' && (
        <Card className="space-y-3">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <Shield className="h-5 w-5 text-sky-400" /> User Management ({user.is_demo ? 'Demo Sandbox Scope' : 'All Accounts'})
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                <tr>
                  <th className="py-2 pr-4">Name</th>
                  <th className="py-2 pr-4">Email</th>
                  <th className="py-2 pr-4">Role</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2 pr-4 font-medium">{u.full_name}</td>
                    <td className="py-2 pr-4 font-mono-tech">{u.email}</td>
                    <td className="py-2 pr-4 uppercase">{u.role}</td>
                    <td className="py-2"><Badge tone={u.is_active ? 'success' : 'danger'}>{u.is_active ? 'Active' : 'Disabled'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {(user?.role === 'admin' || user?.role === 'inspector') && auditLogs.length > 0 && (
        <Card className="space-y-3">
          <h2 className="font-display text-base font-bold">Recent Security & Inspection Audit Logs</h2>
          <div className="max-h-64 overflow-y-auto space-y-1.5 font-mono-tech text-[11px]">
            {auditLogs.map((l) => (
              <div key={l.id} className="flex flex-wrap justify-between rounded bg-[var(--bg-secondary)] px-3 py-1.5">
                <span className="text-sky-400">{l.action} ({l.resource_type}#{l.resource_id})</span>
                <span className="text-[var(--text-secondary)]">{l.created_at}</span>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
