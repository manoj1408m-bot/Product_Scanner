import React, { useEffect, useState } from 'react'
import { AlertTriangle, TrendingUp } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '@/lib/api'
import { Badge, Card } from '@/components/ui/primitives'

export const PredictiveIntelligencePage: React.FC = () => {
  const [data, setData] = useState<any>(null)

  useEffect(() => {
    api.get<any>('/api/analytics/predictive').then(setData).catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Predictive Inspection Intelligence</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          {data?.model_type} — {data?.disclaimer}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <TrendingUp className="h-5 w-5 text-sky-400" /> Inspection Priority Ranking
            </div>
            <Badge tone="info">Explainable Triage</Badge>
          </div>
          <div className="space-y-3">
            {(data?.priority_ranking || []).map((row: any) => (
              <div key={row.category} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-display text-sm font-bold">{row.category}</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono-tech text-sky-400">Score: {row.priority_score}</span>
                    <Badge tone={row.priority_tier === 'High' ? 'danger' : row.priority_tier === 'Elevated' ? 'warning' : 'success'}>
                      {row.priority_tier} Priority
                    </Badge>
                  </div>
                </div>
                <p className="text-[var(--text-secondary)]">{row.explanation}</p>
              </div>
            ))}
          </div>
        </Card>

        <div className="lg:col-span-5 space-y-6">
          <Card className="space-y-3">
            <h2 className="font-display text-sm font-bold">Recurring Declaration Gaps</h2>
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.recurring_violations || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="declaration" tick={{ fill: '#94A3B8', fontSize: 10 }} />
                  <YAxis allowDecimals={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
                  <Tooltip contentStyle={{ backgroundColor: '#0D1424', border: '1px solid #334155', fontSize: 12 }} />
                  <Bar dataKey="count" fill="#6366F1" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card className="space-y-3">
            <h2 className="font-display text-sm font-bold">Batch-Level Issue Patterns</h2>
            {(data?.batch_patterns || []).map((bp: any, idx: number) => (
              <div key={idx} className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs space-y-1">
                <div className="font-semibold">{bp.product} <span className="font-mono-tech text-amber-400">({bp.batch_number})</span></div>
                <div className="text-[var(--text-secondary)]">{bp.pattern}</div>
                <div className="text-sky-300">{bp.recommendation}</div>
              </div>
            ))}
            <div className="flex items-start gap-2 pt-2 text-[11px] text-[var(--text-secondary)]">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
              {data?.upgrade_note}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
