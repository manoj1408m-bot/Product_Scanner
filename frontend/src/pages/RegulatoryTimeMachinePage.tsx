import React, { useEffect, useState } from 'react'
import { Calendar, History } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, Input, Select, StatusBadge } from '@/components/ui/primitives'

export const RegulatoryTimeMachinePage: React.FC = () => {
  const [rules, setRules] = useState<any[]>([])
  const [targetDate, setTargetDate] = useState('2026-12-07')
  const [category, setCategory] = useState('Packaged foods')
  const [simResult, setSimResult] = useState<any>(null)

  useEffect(() => {
    api.get<any[]>('/api/rules').then(setRules).catch(() => {})
  }, [])

  const runTimeTravelEval = async () => {
    const res = await api.post<any>('/api/compliance/evaluate', {
      category,
      declarations: {
        product_name: 'Digestive Biscuits',
        net_quantity: '200 g',
        unit_of_measurement: 'g',
        mrp: '₹50',
        manufacturing_date: '08/2026',
        expiry_date: '08/2027',
        batch_number: 'B2608',
        manufacturer_name: 'NutriGrain Foods Pvt Ltd',
        manufacturer_address: 'MIDC Pune 411019',
        consumer_care_number: '18001234567',
        ingredients: 'Whole Wheat Flour, Sugar',
      },
      rule_version_date: targetDate,
      captured_sides: ['front', 'back'],
    })
    setSimResult(res)
  }

  useEffect(() => {
    runTimeTravelEval().catch(() => {})
  }, [targetDate, category])

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Regulatory Time Machine</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Browse verified Legal Metrology rule versions and simulate packaging compliance against historical or current effective dates.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-sky-400" />
            <Input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} className="w-40 font-mono-tech" />
          </div>
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-44">
            <option value="Packaged foods">Packaged foods</option>
            <option value="Cosmetics">Cosmetics</option>
            <option value="Imported commodities">Imported commodities</option>
          </Select>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2019-06-01')}>Pre-2022 USP</Button>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2026-12-07')}>Current 2026</Button>
        </div>
      </div>

      {/* Simulation output for selected date */}
      {simResult && (
        <Card className="space-y-3 border-sky-500/30">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <History className="h-5 w-5 text-sky-400" /> Evaluation Snapshot on {targetDate} (Sample Label without Unit Sale Price)
            </div>
            <StatusBadge status={simResult.overall_status} />
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Notice how selecting a date before <strong className="text-sky-400">2022-10-01</strong> marks Unit Sale Price (Rule 6(1)(e) Amendment) as <em>Not Applicable</em>, whereas dates on or after 2022-10-01 flag missing USP!
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {(simResult.findings || []).map((f: any) => (
              <div key={f.rule_code} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-mono-tech text-sky-400">{f.rule_code}</span>
                  <StatusBadge status={f.status} />
                </div>
                <div className="font-medium">{f.what_was_checked}</div>
                <div className="text-[11px] text-[var(--text-secondary)]">Version: {f.rule_version}</div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Amendment Timeline */}
      <Card className="space-y-4">
        <h2 className="font-display text-base font-bold">Verified Regulatory Amendment Timeline</h2>
        <div className="space-y-3">
          {rules.map((r) => (
            <div key={r.id} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-sky-400 mr-2">{r.rule_code}</span>
                  <span className="font-semibold text-sm">{r.title}</span>
                </div>
                <Badge tone={r.verification_status === 'verified' ? 'success' : 'warning'}>
                  {r.verification_status.toUpperCase()}
                </Badge>
              </div>
              <div className="space-y-2 pt-1">
                {(r.versions || []).map((v: any) => (
                  <div key={v.id} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-card)] p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-tech text-indigo-400">v{v.version} • Effective: {v.effective_date}</span>
                      <Badge tone={v.status_label === 'effective' ? 'info' : v.status_label === 'historical' ? 'neutral' : 'warning'}>
                        {v.status_label}
                      </Badge>
                    </div>
                    {v.previous_requirement && (
                      <div className="mt-1 text-[11px] text-[var(--text-secondary)]">Previous: {v.previous_requirement}</div>
                    )}
                    <div className="mt-1">{v.updated_requirement}</div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
