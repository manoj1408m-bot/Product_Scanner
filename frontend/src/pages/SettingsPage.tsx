import React, { useEffect, useState } from 'react'
import { Accessibility, Moon, RefreshCw, Shield, Sun } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { Badge, Button, Card } from '@/components/ui/primitives'

export const SettingsPage: React.FC = () => {
  const { user } = useAuth()
  const { theme, reducedMotion, toggleTheme, toggleReducedMotion } = useTheme()
  const [users, setUsers] = useState<any[]>([])
  const [auditLogs, setAuditLogs] = useState<any[]>([])
  const [regAlerts, setRegAlerts] = useState<any[]>([])
  const [monitorStatus, setMonitorStatus] = useState('')
  const [checkingRegs, setCheckingRegs] = useState(false)

  useEffect(() => {
    if (user?.role === 'admin') {
      api.get<any[]>('/api/admin/users').then(setUsers).catch(() => {})
    }
    if (user?.role === 'admin' || user?.role === 'inspector') {
      api.get<any[]>('/api/admin/audit-logs?limit=20').then(setAuditLogs).catch(() => {})
      api.get<any[]>('/api/admin/regulations/alerts').then(setRegAlerts).catch(() => {})
    }
  }, [user])

  const handleCheckRegUpdates = async () => {
    setCheckingRegs(true)
    setMonitorStatus('')
    try {
      const res = await api.post<any>('/api/admin/regulations/check-updates', {})
      setMonitorStatus(`Checked ${res.checked_count} official sources: ${res.new_alerts_count} change(s) queued for human review (${res.unreachable_count} unreachable).`)
      const updated = await api.get<any[]>('/api/admin/regulations/alerts')
      setRegAlerts(updated)
    } catch (err: any) {
      setMonitorStatus(err.message || 'Check failed.')
    } finally {
      setCheckingRegs(false)
    }
  }

  const handleReviewAlert = async (alertId: number, decision: 'approved' | 'rejected') => {
    try {
      await api.post(`/api/admin/regulations/alerts/${alertId}/review`, { decision, notes: `Admin ${decision}` })
      const updated = await api.get<any[]>('/api/admin/regulations/alerts')
      setRegAlerts(updated)
    } catch (err: any) {
      setMonitorStatus(err.message || 'Review failed.')
    }
  }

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

      {(user?.role === 'admin' || user?.role === 'inspector') && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-bold">Government Regulation Update Monitoring</h2>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Checks DoCA, FSSAI, CDSCO, and BIS portals via SHA-256 content digests. Unreviewed updates are never auto-activated into law.
              </p>
            </div>
            <Button size="sm" variant="outline" onClick={handleCheckRegUpdates} disabled={checkingRegs}>
              <RefreshCw className={`h-3.5 w-3.5 ${checkingRegs ? 'animate-spin' : ''}`} /> Check Official Sources
            </Button>
          </div>
          {monitorStatus && <div className="rounded-lg bg-sky-500/10 px-3 py-2 text-xs text-sky-300">{monitorStatus}</div>}
          {regAlerts.length > 0 ? (
            <div className="space-y-2">
              {regAlerts.map((a) => (
                <div key={a.id} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono-tech text-sky-400">{a.source_doc_code} • {a.government_authority}</span>
                    <Badge tone={a.review_status === 'approved' ? 'success' : a.review_status === 'rejected' ? 'danger' : 'warning'}>
                      {a.review_status}
                    </Badge>
                  </div>
                  <div className="font-semibold">{a.detected_title}</div>
                  <div className="text-[11px] text-[var(--text-secondary)] line-clamp-2">{a.detected_summary}</div>
                  {user?.role === 'admin' && !user?.is_demo && a.review_status === 'pending_review' && (
                    <div className="flex gap-2 pt-1">
                      <Button size="sm" onClick={() => handleReviewAlert(a.id, 'approved')}>Approve Digest</Button>
                      <Button size="sm" variant="outline" onClick={() => handleReviewAlert(a.id, 'rejected')}>Reject</Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="text-xs text-[var(--text-secondary)]">No pending regulatory update alerts queued.</div>
          )}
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
