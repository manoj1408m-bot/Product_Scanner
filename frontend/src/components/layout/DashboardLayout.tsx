import React, { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  BookOpen,
  Box,
  Camera,
  CheckCircle2,
  Eye,
  FileText,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  Layers,
  Loader2,
  LogOut,
  Menu,
  Moon,
  Scale,
  SearchCheck,
  Settings,
  Sun,
  TrendingUp,
  Wifi,
  WifiOff,
  Wrench,
  X,
} from 'lucide-react'
import { useAuth, type UserRole } from '@/context/AuthContext'
import { useScanJobs } from '@/context/ScanJobsContext'
import { useTheme } from '@/context/ThemeContext'
import { Badge, Button } from '@/components/ui/primitives'
import { getOfflineDrafts } from '@/lib/offlineDb'

interface NavItem {
  to: string
  label: string
  icon: React.ComponentType<{ className?: string }>
  roles?: UserRole[]
  end?: boolean
}

interface NavGroup {
  heading: string
  items: NavItem[]
}

const NAV_GROUPS: NavGroup[] = [
  {
    heading: 'OVERVIEW',
    items: [{ to: '/app', label: 'Dashboard', icon: LayoutDashboard, end: true }],
  },
  {
    heading: 'INVESTIGATION',
    items: [
      { to: '/app/investigate', label: 'Start Investigation', icon: SearchCheck },
      { to: '/app/scanner', label: 'Live Scanner', icon: Camera },
      { to: '/app/history', label: 'Investigation History', icon: FileText },
    ],
  },
  {
    heading: 'VERIFICATION',
    items: [
      { to: '/app/quad-layer', label: 'Quad-Layer Verification', icon: Layers },
      { to: '/app/quantity', label: 'Physical Quantity Verification', icon: Scale },
      { to: '/app/forensics', label: 'Label Forensics', icon: Eye, roles: ['inspector', 'manufacturer', 'admin'] },
    ],
  },
  {
    heading: 'INTELLIGENCE',
    items: [
      { to: '/app/digital-twin', label: 'Product Digital Twin', icon: Box, roles: ['inspector', 'manufacturer', 'admin'] },
      { to: '/app/batches', label: 'Batch Intelligence', icon: GitBranch, roles: ['inspector', 'manufacturer', 'admin'] },
      { to: '/app/time-machine', label: 'Regulatory Time Machine', icon: History, roles: ['inspector', 'manufacturer', 'admin'] },
      { to: '/app/predictive', label: 'Predictive Intelligence', icon: TrendingUp, roles: ['inspector', 'admin'] },
      { to: '/app/stress-lab', label: 'Stress Testing Lab', icon: FlaskConical, roles: ['inspector', 'admin'] },
    ],
  },
  {
    heading: 'COMPLIANCE',
    items: [
      { to: '/app/repair-studio', label: 'Compliance Repair Studio', icon: Wrench, roles: ['manufacturer', 'inspector', 'admin'] },
      { to: '/app/rules', label: 'Legal Rule Library', icon: BookOpen },
      { to: '/app/reports', label: 'Reports', icon: FileText },
    ],
  },
  {
    heading: 'SYSTEM',
    items: [{ to: '/app/settings', label: 'Settings', icon: Settings }],
  },
]

export const DashboardLayout: React.FC = () => {
  const { user, logout } = useAuth()
  const { theme, toggleTheme } = useTheme()
  const { jobs, activeJobs, notifications, selectScan, cancelScanJob, dismissNotification } = useScanJobs()
  const navigate = useNavigate()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [scanMenuOpen, setScanMenuOpen] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
  const [draftCount, setDraftCount] = useState(0)

  const latestJob = jobs[0] || null
  const primaryActive = activeJobs[0] || null

  const openScanView = async (scanId: string) => {
    setScanMenuOpen(false)
    await selectScan(scanId)
    navigate(`/app/scanner?scanId=${encodeURIComponent(scanId)}`)
  }

  useEffect(() => {
    const onOnline = () => setOnline(true)
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    getOfflineDrafts().then((d) => setDraftCount(d.length)).catch(() => {})
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [])

  const visibleGroups = NAV_GROUPS.map((g) => ({
    heading: g.heading,
    items: g.items.filter((item) => !item.roles || (user && item.roles.includes(user.role))),
  })).filter((g) => g.items.length > 0)

  return (
    <div className="flex min-h-screen bg-[var(--bg-primary)] text-[var(--text-primary)]">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-secondary)] transition-transform duration-150 lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-4 py-3">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-sky-500 font-display text-xs font-bold text-slate-950">
              N
            </div>
            <div>
              <div className="font-display text-sm font-semibold leading-none tracking-tight">NIYAM 360</div>
              <div className="text-[10px] text-[var(--text-secondary)]">Regulatory Inspection</div>
            </div>
          </Link>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden rounded p-1 text-[var(--text-secondary)]"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-4">
          {visibleGroups.map((group) => (
            <div key={group.heading} className="space-y-0.5">
              <div className="px-2.5 pb-1 text-[10px] font-semibold tracking-wider text-[var(--text-secondary)]/80">
                {group.heading}
              </div>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 ${
                      isActive
                        ? 'bg-sky-500/15 text-sky-400'
                        : 'text-[var(--text-secondary)] hover:bg-slate-800/40 hover:text-[var(--text-primary)]'
                    }`
                  }
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="border-t border-[var(--border-subtle)] p-3 space-y-2">
          <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-card)] px-2.5 py-2 text-xs">
            <div className="font-medium truncate">{user?.full_name}</div>
            <div className="mt-1 flex items-center justify-between">
              <span className="font-mono-tech text-[10px] uppercase text-sky-400">{user?.role}</span>
              {user?.is_demo && <span className="font-mono-tech text-[10px] text-[var(--text-secondary)]">DEMO</span>}
            </div>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="w-full justify-start text-rose-400 hover:text-rose-300"
            onClick={() => {
              logout()
              navigate('/auth')
            }}
          >
            <LogOut className="h-4 w-4" /> Sign Out
          </Button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-primary)]/95 px-4 py-2.5 backdrop-blur-sm sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden rounded-md border border-[var(--border-subtle)] p-1.5"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2">
              {online ? (
                <Badge tone="success"><Wifi className="h-3 w-3" /> Online</Badge>
              ) : (
                <Badge tone="warning"><WifiOff className="h-3 w-3" /> Offline Draft Mode</Badge>
              )}
              {draftCount > 0 && (
                <Link to="/app/scanner">
                  <Badge tone="info">{draftCount} Local Draft(s)</Badge>
                </Link>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {jobs.length > 0 && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setScanMenuOpen((v) => !v)}
                  className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer transition ${
                    primaryActive
                      ? 'border-sky-500/50 bg-sky-500/15 text-sky-300'
                      : latestJob?.status === 'failed'
                        ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                        : latestJob?.status === 'completed'
                          ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                          : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-[var(--text-secondary)]'
                  }`}
                  title="Background Scan Queue"
                >
                  {primaryActive ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400 shrink-0" />
                      <span className="hidden sm:inline">
                        Scanning ({activeJobs.length}) • {primaryActive.current_stage_label} • {primaryActive.progress_pct}%
                      </span>
                      <span className="sm:hidden">{activeJobs.length} Active ({primaryActive.progress_pct}%)</span>
                    </>
                  ) : latestJob?.status === 'failed' ? (
                    <>
                      <AlertTriangle className="h-3.5 w-3.5 text-rose-400 shrink-0" />
                      <span className="hidden sm:inline">Scan Failed</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                      <span className="hidden sm:inline">Scan Completed • View Result</span>
                      <span className="sm:hidden">Result Ready</span>
                    </>
                  )}
                </button>

                {scanMenuOpen && (
                  <div className="absolute right-0 mt-2 w-80 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-card)] p-3 shadow-2xl z-50 space-y-2.5">
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span>Background Scans ({jobs.length})</span>
                      <button
                        type="button"
                        onClick={() => setScanMenuOpen(false)}
                        className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                        aria-label="Close scan queue"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="max-h-72 overflow-y-auto space-y-2">
                      {jobs.slice(0, 6).map((j) => {
                        const isActive = j.status === 'queued' || j.status === 'processing'
                        return (
                          <div
                            key={j.scan_id}
                            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5 text-xs space-y-1.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold truncate">
                                {j.product_name || j.original_filename || j.scan_id}
                              </span>
                              <Badge
                                tone={
                                  j.status === 'completed'
                                    ? 'success'
                                    : j.status === 'failed'
                                      ? 'danger'
                                      : j.status === 'cancelled'
                                        ? 'warning'
                                        : 'info'
                                }
                              >
                                {isActive ? `${j.progress_pct}%` : j.status}
                              </Badge>
                            </div>
                            <div className="text-[11px] text-[var(--text-secondary)] truncate">
                              {j.current_stage_label}
                            </div>
                            {isActive && (
                              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                                <div
                                  className="h-full bg-sky-400 transition-all"
                                  style={{ width: `${j.progress_pct}%` }}
                                />
                              </div>
                            )}
                            <div className="flex items-center justify-between gap-2 pt-0.5">
                              <span className="font-mono-tech text-[10px] text-[var(--text-secondary)]">{j.scan_id}</span>
                              <div className="flex items-center gap-1.5">
                                {isActive && (
                                  <button
                                    type="button"
                                    onClick={() => cancelScanJob(j.scan_id)}
                                    className="rounded border border-rose-500/40 px-2 py-0.5 text-[11px] text-rose-300 hover:bg-rose-500/10 cursor-pointer"
                                  >
                                    Cancel
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => openScanView(j.scan_id)}
                                  className="rounded bg-sky-500/20 px-2 py-0.5 text-[11px] font-medium text-sky-300 hover:bg-sky-500/30 cursor-pointer"
                                >
                                  {j.status === 'completed' ? 'View Result' : 'Open Scan'}
                                </button>
                              </div>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}

            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-lg border border-[var(--border-subtle)] p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              aria-label="Toggle theme"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <Link to="/app/investigate">
              <Button size="sm">New Investigation</Button>
            </Link>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6">
          <Outlet />
        </main>

        {/* Global Scan Completion / Failure Notifications across all dashboard sections */}
        {notifications.length > 0 && (
          <div className="fixed bottom-4 right-4 z-50 w-80 max-w-[92vw] space-y-2">
            {notifications.map((n) => (
              <div
                key={n.id}
                className={`rounded-xl border p-3.5 shadow-2xl backdrop-blur-md text-xs space-y-2 ${
                  n.status === 'completed'
                    ? 'border-emerald-500/50 bg-slate-950/95 text-slate-100'
                    : 'border-rose-500/50 bg-slate-950/95 text-slate-100'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-semibold">
                    {n.status === 'completed' ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
                    )}
                    <span className="truncate">{n.title}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => dismissNotification(n.id)}
                    className="text-slate-400 hover:text-white cursor-pointer"
                    aria-label="Dismiss scan notification"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="text-[11px] text-slate-300">{n.message}</div>
                <div className="flex justify-end gap-2">
                  <Button
                    size="sm"
                    onClick={() => {
                      dismissNotification(n.id)
                      openScanView(n.scanId)
                    }}
                  >
                    View Result
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
