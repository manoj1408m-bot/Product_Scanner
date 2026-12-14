import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileSearch,
  Layers,
  ShieldAlert,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '@/lib/api'
import { Badge, Card, Skeleton, StatusBadge } from '@/components/ui/primitives'

interface DashboardData {
  metrics: {
    total_inspections: number
    completed_investigations: number
    passed_evaluated_checks: number
    potential_violations: number
    pending_manual_reviews: number
    avg_processing_time_ms: number
    verified_rules_count: number
  }
  activity_series: Array<{ date: string; inspections: number }>
  frequent_issues: Array<{ issue: string; count: number }>
  category_distribution: Array<{ category: string; count: number }>
  rule_activity: Array<{ rule_code: string; evaluations: number }>
  batch_alerts: Array<{ batch_number: string; product_name: string; flags: string[]; observations_count: number }>
  recent_investigations: Array<{
    id: number
    investigation_code: string
    title: string
    barcode: string | null
    status: string
    overall_status: string
    declaration_coverage: number
    is_demo: boolean
    created_at: string
  }>
  data_transparency_note: string
}

export const OverviewPage: React.FC = () => {
  const [data, setData] = useState<DashboardData | null>(null)
  const [includeDemo, setIncludeDemo] = useState(true)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    api
      .get<DashboardData>(`/api/analytics/dashboard?include_demo=${includeDemo}`)
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [includeDemo])

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-6">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
        <Skeleton className="h-72" />
      </div>
    )
  }

  const m = data?.metrics

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
          <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Regulatory Intelligence Overview</h1>
          <p className="text-xs text-[var(--text-secondary)]">{data?.data_transparency_note}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setIncludeDemo((v) => !v)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-medium hover:border-sky-400 cursor-pointer"
          >
            {includeDemo ? 'Showing Real + Demo Records' : 'Showing Real Records Only'}
          </button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-6">
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Total Investigations</span>
            <FileSearch className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 font-display text-2xl font-semibold">{m?.total_inspections ?? 0}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Completed</span>
            <Activity className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 font-display text-2xl font-semibold">{m?.completed_investigations ?? 0}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Passed Checks</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 font-display text-2xl font-semibold text-emerald-400">{m?.passed_evaluated_checks ?? 0}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Potential Issues</span>
            <ShieldAlert className="h-4 w-4 text-rose-400" />
          </div>
          <div className="mt-2 font-display text-2xl font-semibold text-rose-400">{m?.potential_violations ?? 0}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Pending Reviews</span>
            <AlertTriangle className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 font-display text-2xl font-semibold text-amber-400">{m?.pending_manual_reviews ?? 0}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Average Processing Time</span>
            <Clock className="h-4 w-4 text-[var(--text-secondary)]" />
          </div>
          <div className="mt-2 font-mono-tech text-xl font-semibold">{m?.avg_processing_time_ms ?? 0} ms</div>
        </Card>
      </div>

      {/* Analytics */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-6 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-semibold">Investigation Activity</h2>
            <Badge tone="info">Stored Records</Badge>
          </div>
          <div className="h-56">
            {(data?.activity_series || []).length === 0 ? (
              <div className="flex h-full items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-xs text-[var(--text-secondary)]">
                No investigation data available yet.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data?.activity_series || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="date" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                  <Tooltip contentStyle={{ backgroundColor: '#0D1424', border: '1px solid #334155', fontSize: 12 }} />
                  <Area type="monotone" dataKey="inspections" stroke="#38BDF8" fill="rgba(56,189,248,0.18)" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card className="lg:col-span-6 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-semibold">Common Compliance Findings</h2>
            <Badge tone="warning">Rule Findings</Badge>
          </div>
          <div className="h-56">
            {(data?.frequent_issues || []).length === 0 ? (
              <div className="flex h-full items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-xs text-[var(--text-secondary)]">
                No investigation data available yet.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.frequent_issues || []} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis type="number" allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                  <YAxis type="category" dataKey="issue" width={150} tick={{ fill: '#94A3B8', fontSize: 10 }} />
                  <Tooltip contentStyle={{ backgroundColor: '#0D1424', border: '1px solid #334155', fontSize: 12 }} />
                  <Bar dataKey="count" fill="#F59E0B" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      {/* Category Distribution, Rule Activity & Batch Alerts */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="space-y-3">
          <h2 className="font-display text-base font-semibold">Product Category Distribution</h2>
          <div className="space-y-2">
            {(data?.category_distribution || []).length === 0 ? (
              <div className="rounded-md bg-[var(--bg-secondary)] px-3 py-3 text-xs text-[var(--text-secondary)]">
                No investigation data available yet.
              </div>
            ) : (
              (data?.category_distribution || []).map((c) => (
                <div key={c.category} className="flex items-center justify-between rounded-md bg-[var(--bg-secondary)] px-3 py-2 text-xs">
                  <span>{c.category}</span>
                  <span className="font-mono-tech font-semibold text-sky-400">{c.count}</span>
                </div>
              ))
            )}
          </div>
        </Card>

        <Card className="space-y-3">
          <h2 className="font-display text-base font-semibold">Legal Rule Activity ({m?.verified_rules_count ?? 0} Verified)</h2>
          <div className="space-y-2">
            {(data?.rule_activity || []).length === 0 ? (
              <div className="rounded-md bg-[var(--bg-secondary)] px-3 py-3 text-xs text-[var(--text-secondary)]">
                No investigation data available yet.
              </div>
            ) : (
              (data?.rule_activity || []).slice(0, 5).map((r) => (
                <div key={r.rule_code} className="flex items-center justify-between rounded-md bg-[var(--bg-secondary)] px-3 py-2 text-xs">
                  <span className="font-mono-tech">{r.rule_code}</span>
                  <span className="font-mono-tech text-sky-400">{r.evaluations} evals</span>
                </div>
              ))
            )}
          </div>
        </Card>

        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-semibold">Batch-Level Alerts</h2>
            <Link to="/app/batches" className="text-xs text-sky-400 hover:underline">Explore</Link>
          </div>
          <div className="space-y-2">
            {(data?.batch_alerts || []).length === 0 ? (
              <div className="rounded-md bg-[var(--bg-secondary)] px-3 py-3 text-xs text-[var(--text-secondary)]">
                No investigation data available yet.
              </div>
            ) : (
              (data?.batch_alerts || []).map((b) => (
                <div key={b.batch_number} className="rounded-md border border-amber-500/30 bg-amber-500/5 p-2.5 text-xs">
                  <div className="flex items-center justify-between font-medium">
                    <span>{b.product_name}</span>
                    <span className="font-mono-tech text-amber-400">{b.batch_number}</span>
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--text-secondary)]">{b.flags[0]}</p>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {/* Recent Investigations Table */}
      <Card className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-base font-bold">Recent Investigations</h2>
          <Link to="/app/history" className="inline-flex items-center gap-1 text-xs text-sky-400 hover:underline">
            View All <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
              <tr>
                <th className="py-2.5 pr-4">Code</th>
                <th className="py-2.5 pr-4">Investigation</th>
                <th className="py-2.5 pr-4">Barcode</th>
                <th className="py-2.5 pr-4">Coverage</th>
                <th className="py-2.5 pr-4">Compliance Status</th>
                <th className="py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {(data?.recent_investigations || []).map((inv) => (
                <tr key={inv.id} className="hover:bg-slate-800/20">
                  <td className="py-2.5 pr-4 font-mono-tech text-sky-400">{inv.investigation_code}</td>
                  <td className="py-2.5 pr-4 font-medium">
                    {inv.title}
                    {inv.is_demo && <Badge tone="warning" className="ml-2">DEMO</Badge>}
                  </td>
                  <td className="py-2.5 pr-4 font-mono-tech">{inv.barcode || '—'}</td>
                  <td className="py-2.5 pr-4 font-mono-tech">{inv.declaration_coverage}%</td>
                  <td className="py-2.5 pr-4"><StatusBadge status={inv.overall_status} /></td>
                  <td className="py-2.5 text-right">
                    <Link to={`/app/investigate?id=${inv.id}`} className="text-sky-400 hover:underline inline-flex items-center gap-1">
                      <Layers className="h-3.5 w-3.5" /> Inspect
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
