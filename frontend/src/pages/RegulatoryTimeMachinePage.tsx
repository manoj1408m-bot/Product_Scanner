import React, { useEffect, useState } from 'react'
import { Calendar, ExternalLink, History } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, Input, Select, StatusBadge } from '@/components/ui/primitives'

function versionBadgeInfo(statusLabel: string): { text: string; tone: 'success' | 'neutral' | 'warning' | 'danger' | 'info' } {
  switch (statusLabel) {
    case 'effective':
      return { text: 'Currently Effective', tone: 'success' }
    case 'historical':
      return { text: 'Historical', tone: 'neutral' }
    case 'superseded':
      return { text: 'Superseded', tone: 'neutral' }
    case 'published_not_yet_effective':
    case 'future':
      return { text: 'Published (Not Yet Effective)', tone: 'warning' }
    case 'draft':
    case 'unverified_draft':
      return { text: 'Draft / Quarantined', tone: 'danger' }
    default:
      return { text: statusLabel, tone: 'info' }
  }
}

export const RegulatoryTimeMachinePage: React.FC = () => {
  const [rules, setRules] = useState<any[]>([])
  const [targetDate, setTargetDate] = useState('2026-12-14')
  const [category, setCategory] = useState('Packaged foods')
  const [simResult, setSimResult] = useState<any>(null)

  useEffect(() => {
    api.get<any[]>('/api/rules').then(setRules).catch(() => {})
  }, [])

  const runTimeTravelEval = async () => {
    const res = await api.post<any>('/api/compliance/evaluate', {
      category,
      declarations: {
        product_name: category === 'Cosmetics' ? 'Botanical Skin Serum' : category === 'Electronic accessories' ? 'USB Power Adapter' : 'Whole Wheat Biscuits',
        net_quantity: category === 'Cosmetics' ? '50 ml' : '200 g',
        unit_of_measurement: category === 'Cosmetics' ? 'ml' : 'g',
        mrp: '₹50',
        manufacturing_date: '08/2026',
        expiry_date: '08/2027',
        batch_number: 'B2608',
        manufacturer_name: 'Sample Packaging Entity Pvt Ltd',
        manufacturer_address: 'MIDC Pune 411019',
        consumer_care_number: '18001234567',
        ingredients: category === 'Electronic accessories' ? undefined : 'Natural Extracts, Aqua',
        nutritional_info: category === 'Packaged foods' ? 'Energy 450 kcal per 100g' : undefined,
        veg_non_veg: category === 'Packaged foods' ? 'Vegetarian' : undefined,
      },
      rule_version_date: targetDate,
      is_imported: category === 'Imported commodities',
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
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
          <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Regulatory Time Machine</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Compare historical, currently effective, and amended Legal Metrology rule versions by date.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-sky-400" />
            <Input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} className="w-40 font-mono-tech" />
          </div>
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-48">
            <option value="Packaged foods">Packaged foods</option>
            <option value="Cosmetics">Cosmetics</option>
            <option value="Electronic accessories">Electronic accessories</option>
            <option value="Imported commodities">Imported commodities</option>
          </Select>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2017-06-01')}>2017 Pre-Origin</Button>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2019-06-01')}>2019 Pre-USP</Button>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2023-06-01')}>2023 Transition</Button>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2026-12-14')}>Current 2026</Button>
          <Button size="sm" variant="outline" onClick={() => setTargetDate('2099-02-01')}>Future 2099</Button>
        </div>
      </div>

      {/* Simulation output for selected date */}
      {simResult && (
        <Card className="space-y-3 border-sky-500/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <History className="h-5 w-5 text-sky-400" /> Regulatory Evaluation Snapshot as of {targetDate} ({category})
            </div>
            <StatusBadge status={simResult.overall_status} />
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Evaluates rules strictly active on <strong className="text-sky-400 font-mono-tech">{targetDate}</strong>. Sample excludes Unit Sale Price & Country of Origin so amendment transitions are visible immediately (e.g. Pre-2018 vs Post-2018 Rule 6(10), Pre-2022 vs Post-2024 G.S.R. 722(E) Unit Sale Price).
          </p>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {(simResult.findings || []).map((f: any) => (
              <div key={f.rule_code} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-tech text-sky-400">{f.rule_code}</span>
                  <StatusBadge status={f.status} />
                </div>
                <div className="font-medium">{f.what_was_checked}</div>
                <div className="text-[11px] text-indigo-300">{f.government_authority}</div>
                <div className="text-[11px] text-[var(--text-secondary)]">
                  Version: {f.rule_version}{f.official_document_ref ? ` • ${f.official_document_ref}` : ''}
                </div>
                <div className="text-[11px] text-[var(--text-secondary)]">{f.explanation}</div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Amendment Comparison Table */}
      <Card className="space-y-4">
        <h2 className="font-display text-base font-semibold">Regulatory Version Comparison</h2>
        <div className="space-y-4">
          {rules.map((r) => (
            <div key={r.id} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono-tech text-sky-400 mr-2">{r.rule_code}</span>
                  <span className="font-semibold text-sm">{r.title}</span>
                  <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                    {r.government_authority} • {r.regulation_name} ({r.clause_reference})
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <Badge tone={r.human_review_status === 'quarantined' ? 'danger' : r.verification_status === 'verified' ? 'success' : 'warning'}>
                    {r.human_review_status === 'quarantined' ? 'DRAFT / QUARANTINED' : r.verification_status.toUpperCase()}
                  </Badge>
                  {r.official_source_url && (
                    <a href={r.official_source_url} target="_blank" rel="noreferrer" className="text-sky-400 hover:underline inline-flex items-center gap-1">
                      Source <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </div>
              <div className="overflow-x-auto rounded-md border border-[var(--border-subtle)] bg-[var(--bg-card)]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                    <tr>
                      <th className="px-3 py-2">Version</th>
                      <th className="px-3 py-2">Effective Date</th>
                      <th className="px-3 py-2">Previous Version</th>
                      <th className="px-3 py-2">Current Requirement / Changes</th>
                      <th className="px-3 py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {(r.versions || []).map((v: any) => {
                      const vb = versionBadgeInfo(v.status_label)
                      return (
                        <tr key={v.id} className="align-top">
                          <td className="px-3 py-2 font-mono-tech text-sky-400">
                            v{v.version}
                            {v.official_document_ref && (
                              <div className="text-[10px] text-[var(--text-secondary)]">{v.official_document_ref}</div>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono-tech text-[11px]">
                            <div>{v.effective_date}</div>
                            {v.superseded_date && (
                              <div className="text-[10px] text-[var(--text-secondary)]">Superseded: {v.superseded_date}</div>
                            )}
                          </td>
                          <td className="px-3 py-2 text-[11px] text-[var(--text-secondary)]">
                            {v.previous_requirement || 'Initial baseline'}
                          </td>
                          <td className="px-3 py-2 text-[11px]">{v.updated_requirement}</td>
                          <td className="px-3 py-2">
                            <Badge tone={vb.tone}>{vb.text}</Badge>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
