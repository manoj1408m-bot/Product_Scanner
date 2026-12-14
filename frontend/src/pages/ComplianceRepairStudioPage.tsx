import React, { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlignCenter, AlignLeft, AlignRight, ArrowDown, ArrowUp, Download, Save, Sparkles, Wrench } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, Input, Select, StatusBadge } from '@/components/ui/primitives'

const EDITABLE_FIELDS = [
  { key: 'product_name', label: 'Common / Generic Product Name', placeholder: 'e.g. Botanical Face Serum' },
  { key: 'net_quantity', label: 'Net Quantity (Standard Metric)', placeholder: 'e.g. 30 ml' },
  { key: 'unit_of_measurement', label: 'Unit of Measurement', placeholder: 'e.g. ml or g' },
  { key: 'mrp', label: 'MRP (Inclusive of all taxes)', placeholder: 'e.g. ₹399.00' },
  { key: 'unit_sale_price', label: 'Unit Sale Price (USP)', placeholder: 'e.g. ₹13.30/ml' },
  { key: 'manufacturing_date', label: 'Month & Year of Manufacture', placeholder: 'e.g. 08/2026' },
  { key: 'expiry_date', label: 'Expiry / Best-Before Date', placeholder: 'e.g. 08/2028' },
  { key: 'batch_number', label: 'Batch / Lot Number', placeholder: 'e.g. VP2604C' },
  { key: 'manufacturer_name', label: 'Manufacturer / Importer Name', placeholder: 'Enter registered manufacturer name' },
  { key: 'manufacturer_address', label: 'Complete Postal Address with PIN', placeholder: 'Enter full registered address' },
  { key: 'consumer_care_number', label: 'Consumer Care Phone', placeholder: 'e.g. 1800-XXX-XXXX' },
  { key: 'consumer_care_email', label: 'Consumer Care Email', placeholder: 'e.g. care@brand.example' },
  { key: 'ingredients', label: 'Ingredients List', placeholder: 'Enter ingredient list' },
]

export const ComplianceRepairStudioPage: React.FC = () => {
  const [searchParams] = useSearchParams()
  const [investigations, setInvestigations] = useState<any[]>([])
  const [selectedId, setSelectedId] = useState(searchParams.get('id') || '')
  const [category, setCategory] = useState('Cosmetics')
  const [originalDecls, setOriginalDecls] = useState<Record<string, string>>({})
  const [editedDecls, setEditedDecls] = useState<Record<string, string>>({})
  const [simResult, setSimResult] = useState<any>(null)
  const [fontScale, setFontScale] = useState<'sm' | 'md' | 'lg'>('md')
  const [textAlign, setTextAlign] = useState<'left' | 'center' | 'right'>('left')
  const [blockOrder, setBlockOrder] = useState<string[]>([
    'product_name',
    'net_quantity',
    'mrp',
    'unit_sale_price',
    'manufacturing_date',
    'batch_number',
    'manufacturer_name',
    'consumer_care_number',
  ])
  const [savedNotice, setSavedNotice] = useState('')
  const previewRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    api.get<any[]>('/api/investigations').then((list) => {
      setInvestigations(list)
      const s2 = list.find((i) => i.demo_scenario === 'scenario_2_non_compliant') || list[0]
      if (!selectedId && s2) setSelectedId(String(s2.id))
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (!selectedId) return
    api.get<any>(`/api/investigations/${selectedId}`).then((d) => {
      const flat: Record<string, string> = {}
      ;(d.declarations || []).forEach((item: any) => {
        if (item.extracted_value) flat[item.field_key] = item.extracted_value
      })
      setOriginalDecls(flat)
      setEditedDecls(flat)
      setCategory(d.classification?.confirmed_category || d.classification?.predicted_category || 'Packaged foods')
    }).catch(() => {})
  }, [selectedId])

  useEffect(() => {
    const t = setTimeout(() => {
      api
        .post<any>('/api/compliance/simulate', {
          investigation_id: selectedId ? Number(selectedId) : null,
          category,
          original_declarations: originalDecls,
          corrected_declarations: editedDecls,
          save_correction: false,
        })
        .then(setSimResult)
        .catch(() => {})
    }, 250)
    return () => clearTimeout(t)
  }, [editedDecls, category, selectedId])

  const handleExportMockupPng = () => {
    const canvas = document.createElement('canvas')
    canvas.width = 900
    canvas.height = 600
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = '#0D1424'
    ctx.fillRect(0, 0, 900, 600)
    ctx.strokeStyle = '#38BDF8'
    ctx.lineWidth = 4
    ctx.strokeRect(20, 20, 860, 560)
    ctx.fillStyle = '#38BDF8'
    ctx.font = 'bold 24px sans-serif'
    ctx.fillText(`NIYAM 360 DIGITAL LABEL MOCKUP (${category})`, 40, 60)
    ctx.fillStyle = '#F8FAFC'
    ctx.font = '18px monospace'
    let y = 110
    Object.entries(editedDecls).forEach(([k, v]) => {
      if (v) {
        ctx.fillText(`${k.toUpperCase()}: ${v}`, 40, y)
        y += 34
      }
    })
    ctx.fillStyle = '#94A3B8'
    ctx.font = '13px sans-serif'
    ctx.fillText('Advisory digital mockup only — not an officially approved government label.', 40, 560)
    const link = document.createElement('a')
    link.download = `niyam360-label-mockup-${selectedId || 'draft'}.png`
    link.href = canvas.toDataURL('image/png')
    link.click()
  }

  const moveBlock = (idx: number, dir: -1 | 1) => {
    const target = idx + dir
    if (target < 0 || target >= blockOrder.length) return
    setBlockOrder((prev) => {
      const next = [...prev]
      const tmp = next[idx]
      next[idx] = next[target]
      next[target] = tmp
      return next
    })
  }

  const handleSaveSnapshot = async () => {
    setSavedNotice('')
    await api.post('/api/compliance/simulate', {
      investigation_id: selectedId ? Number(selectedId) : null,
      category,
      original_declarations: originalDecls,
      corrected_declarations: editedDecls,
      layout_components: blockOrder.map((k, idx) => ({ field: k, order: idx, align: textAlign, fontScale })),
      save_correction: true,
      notes: 'Saved from Compliance Repair Studio',
    })
    setSavedNotice('Correction snapshot saved to database history.')
  }

  const beforeCov = simResult?.before?.declaration_coverage ?? 0
  const afterCov = simResult?.after?.declaration_coverage ?? 0
  const delta = simResult?.coverage_delta ?? 0

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Interactive Compliance Repair Studio</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Modify missing declarations on a digital copy and watch deterministic compliance coverage recalculate live.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="sm:w-72">
            {investigations.map((i) => (
              <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
            ))}
          </Select>
          <Button size="sm" variant="secondary" onClick={handleSaveSnapshot}>
            <Save className="h-3.5 w-3.5" /> Save Snapshot
          </Button>
          <Button size="sm" onClick={handleExportMockupPng}>
            <Download className="h-3.5 w-3.5" /> Export PNG
          </Button>
          <Button size="sm" variant="outline" onClick={() => window.print()}>
            <Download className="h-3.5 w-3.5" /> Print / PDF
          </Button>
        </div>
      </div>

      {savedNotice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">{savedNotice}</div>
      )}

      {/* Coverage Banner */}
      <Card className="flex flex-wrap items-center justify-between gap-4 border-sky-500/30 bg-sky-500/5 p-4">
        <div className="flex items-center gap-6">
          <div>
            <div className="text-xs text-[var(--text-secondary)]">Original Coverage</div>
            <div className="font-mono-tech text-xl font-bold text-amber-400">{beforeCov}%</div>
          </div>
          <div className="text-xl text-slate-500">→</div>
          <div>
            <div className="text-xs text-[var(--text-secondary)]">Repaired Coverage</div>
            <div className="font-mono-tech text-xl font-bold text-emerald-400">{afterCov}%</div>
          </div>
          <Badge tone={delta > 0 ? 'success' : 'neutral'}>
            {delta >= 0 ? `+${delta}%` : `${delta}%`} Improvement
          </Badge>
        </div>
        <div className="text-xs text-[var(--text-secondary)]">
          Remaining Potential Violations: <strong className="text-rose-400">{simResult?.after?.summary?.potential_violations ?? 0}</strong>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Editable Declaration Controls */}
        <Card className="lg:col-span-6 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <Wrench className="h-4 w-4 text-sky-400" /> Label Declaration Editor
            </div>
            <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-44 text-xs">
              {['Packaged foods', 'Beverages', 'Cosmetics', 'Personal care', 'Imported commodities', 'Electronic accessories'].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </Select>
          </div>
          <div className="max-h-[480px] overflow-y-auto space-y-2.5 pr-1">
            {EDITABLE_FIELDS.map((f) => {
              const missing = !editedDecls[f.key]
              return (
                <div key={f.key} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <label className="font-medium">{f.label}</label>
                    {missing ? <Badge tone="warning">Missing</Badge> : <Badge tone="success">Present</Badge>}
                  </div>
                  <Input
                    value={editedDecls[f.key] || ''}
                    onChange={(e) => setEditedDecls((prev) => ({ ...prev, [f.key]: e.target.value }))}
                    placeholder={f.placeholder}
                    className={missing ? 'border-amber-500/50' : ''}
                  />
                </div>
              )
            })}
          </div>
        </Card>

        {/* Live Label Mockup & Remaining Findings */}
        <div className="lg:col-span-6 space-y-6">
          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-display text-sm font-bold">
                <Sparkles className="h-4 w-4 text-sky-400" /> Corrected Digital Label Preview
              </div>
              <div className="flex items-center gap-2">
                <div className="flex gap-1">
                  {(['left', 'center', 'right'] as const).map((al) => (
                    <button
                      key={al}
                      type="button"
                      onClick={() => setTextAlign(al)}
                      className={`rounded p-1 cursor-pointer ${textAlign === al ? 'bg-sky-500 text-slate-950' : 'bg-slate-800 text-slate-300'}`}
                      aria-label={`Align ${al}`}
                    >
                      {al === 'left' ? <AlignLeft className="h-3.5 w-3.5" /> : al === 'center' ? <AlignCenter className="h-3.5 w-3.5" /> : <AlignRight className="h-3.5 w-3.5" />}
                    </button>
                  ))}
                </div>
                <div className="flex gap-1">
                  {(['sm', 'md', 'lg'] as const).map((sz) => (
                    <button
                      key={sz}
                      type="button"
                      onClick={() => setFontScale(sz)}
                      className={`rounded px-2 py-0.5 text-[11px] uppercase cursor-pointer ${fontScale === sz ? 'bg-sky-500 text-slate-950 font-bold' : 'bg-slate-800 text-slate-300'}`}
                    >
                      {sz}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <div
              ref={previewRef}
              style={{ textAlign }}
              className={`rounded-xl border-2 border-sky-500/40 bg-[#0D1424] p-5 space-y-2 font-mono-tech ${
                fontScale === 'sm' ? 'text-[11px]' : fontScale === 'lg' ? 'text-sm' : 'text-xs'
              }`}
            >
              {blockOrder.map((bk, idx) => {
                const labelMap: Record<string, string> = {
                  product_name: editedDecls.product_name || 'COMMODITY NAME REQUIRED',
                  net_quantity: `Net Qty: ${editedDecls.net_quantity || '[Missing]'}`,
                  mrp: `MRP: ${editedDecls.mrp || '[Missing]'} (Incl. of all taxes)`,
                  unit_sale_price: `USP: ${editedDecls.unit_sale_price || '[Check applicability]'}`,
                  manufacturing_date: `Mfd / Exp: ${editedDecls.manufacturing_date || '—'} / ${editedDecls.expiry_date || '—'}`,
                  batch_number: `Batch: ${editedDecls.batch_number || '—'}`,
                  manufacturer_name: `Mfd By: ${editedDecls.manufacturer_name || '—'}${editedDecls.manufacturer_address ? `, ${editedDecls.manufacturer_address}` : ''}`,
                  consumer_care_number: `Consumer Care: ${editedDecls.consumer_care_number || '—'} | ${editedDecls.consumer_care_email || '—'}`,
                }
                return (
                  <div
                    key={bk}
                    className={`group flex items-center justify-between gap-2 rounded px-2 py-1 hover:bg-slate-800/60 ${
                      bk === 'product_name' ? 'border-b border-slate-700 pb-2 font-display text-base font-bold text-sky-400' : ''
                    }`}
                  >
                    <span className="flex-1">{labelMap[bk]}</span>
                    <span className="flex gap-1 opacity-0 group-hover:opacity-100 transition">
                      <button type="button" onClick={() => moveBlock(idx, -1)} className="rounded bg-slate-700 p-0.5 cursor-pointer" aria-label="Move up">
                        <ArrowUp className="h-3 w-3" />
                      </button>
                      <button type="button" onClick={() => moveBlock(idx, 1)} className="rounded bg-slate-700 p-0.5 cursor-pointer" aria-label="Move down">
                        <ArrowDown className="h-3 w-3" />
                      </button>
                    </span>
                  </div>
                )
              })}
            </div>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Do not generate false manufacturer details or licenses. Digital mockups are advisory only and not officially approved labels.
            </p>
          </Card>

          <Card className="space-y-3">
            <h3 className="font-display text-sm font-bold">Live Re-Evaluated Rules</h3>
            <div className="max-h-56 overflow-y-auto space-y-2">
              {(simResult?.after?.findings || [])
                .filter((f: any) => f.status !== 'not_applicable')
                .map((f: any) => (
                  <div key={f.rule_code} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--bg-secondary)] px-3 py-2 text-xs">
                    <span className="break-words pr-2 min-w-0 flex-1">{f.what_was_checked}</span>
                    <StatusBadge status={f.status} />
                  </div>
                ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
