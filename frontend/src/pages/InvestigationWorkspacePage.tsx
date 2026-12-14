import React, { useEffect, useState } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Download,
  Edit3,
  ExternalLink,
  FileCheck,
  Layers,
  PlusCircle,
  Receipt,
  ScanBarcode,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { compressImagePreservingReadability } from '@/lib/offlineDb'
import { Badge, Button, Card, Input, Select, StatusBadge } from '@/components/ui/primitives'

export const InvestigationWorkspacePage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const idParam = searchParams.get('id')
  const demoParam = searchParams.get('demo') === 'true'
  const { user } = useAuth()
  const [investigation, setInvestigation] = useState<any>(null)
  const [demoScenarios, setDemoScenarios] = useState<any[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [infoMsg, setInfoMsg] = useState('')

  // New investigation form
  const [title, setTitle] = useState('')
  const [barcode, setBarcode] = useState('')
  const [packageShape, setPackageShape] = useState('box')

  // Upload side
  const [uploadSide, setUploadSide] = useState('front')
  const [language, setLanguage] = useState('en')
  const [showOcrBoxes, setShowOcrBoxes] = useState(true)
  const [presentationMode, setPresentationMode] = useState(demoParam)

  // Manual field edit
  const [editingField, setEditingField] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')

  // Inspector review
  const [reviewDecision, setReviewDecision] = useState('confirmed_violation')
  const [reviewRationale, setReviewRationale] = useState('')

  // Consumer complaint draft modal/toggle
  const [showComplaintDraft, setShowComplaintDraft] = useState(false)

  const loadInvestigation = async (invId: number | string) => {
    setLoading(true)
    setError('')
    try {
      const data = await api.get<any>(`/api/investigations/${invId}`)
      setInvestigation(data)
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    api.get<{ scenarios: any[] }>('/api/demo/scenarios').then((r) => setDemoScenarios(r.scenarios)).catch(() => {})
  }, [])

  useEffect(() => {
    if (idParam) {
      loadInvestigation(idParam)
    } else if (demoParam && demoScenarios.length > 0 && !investigation) {
      loadInvestigation(demoScenarios[0].id)
    }
  }, [idParam, demoParam, demoScenarios.length])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const created = await api.post<any>('/api/investigations', {
        title: title.trim() || 'Packaged Commodity Inspection',
        barcode: barcode.trim() || null,
        package_shape: packageShape,
      })
      setInvestigation(created)
      setSearchParams({ id: String(created.id) })
      setInfoMsg(`Investigation ${created.investigation_code} started.`)
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || [])
    if (files.length === 0 || !investigation) return
    setLoading(true)
    setError('')
    setInfoMsg('')
    try {
      const sideOrder = [uploadSide, 'back', 'left', 'right', 'top', 'bottom']
      let latest = investigation
      for (let idx = 0; idx < files.length; idx++) {
        const prepared = await compressImagePreservingReadability(files[idx])
        const fd = new FormData()
        const targetSide = idx === 0 ? uploadSide : sideOrder[idx % sideOrder.length]
        fd.append('side', targetSide)
        fd.append('language', language)
        fd.append('file', prepared)
        latest = await api.post<any>(`/api/investigations/${investigation.id}/images`, fd)
      }
      setInvestigation(latest)
      setInfoMsg(`Processed ${files.length} label image(s) via OpenCV + OCR + Classifier + Forensics.`)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
      e.target.value = ''
    }
  }

  const handleEvaluate = async () => {
    if (!investigation) return
    setLoading(true)
    setError('')
    try {
      const updated = await api.post<any>(`/api/investigations/${investigation.id}/evaluate`)
      setInvestigation(updated)
      setInfoMsg('Deterministic Legal Metrology evaluation completed.')
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleSaveCorrection = async (fieldKey: string) => {
    if (!investigation) return
    setLoading(true)
    try {
      const updated = await api.patch<any>(`/api/investigations/${investigation.id}/declarations`, {
        field_key: fieldKey,
        new_value: editValue,
        reason: 'Manual verification correction',
      })
      setInvestigation(updated)
      setEditingField(null)
      setInfoMsg(`Updated ${fieldKey} (original OCR value preserved in audit trail).`)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleConfirmCategory = async (cat: string) => {
    if (!investigation) return
    setLoading(true)
    try {
      const updated = await api.post<any>(`/api/investigations/${investigation.id}/classification/confirm`, {
        confirmed_category: cat,
      })
      setInvestigation(updated)
      setInfoMsg(`Category confirmed as ${cat}.`)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleReviewSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!investigation) return
    setLoading(true)
    setError('')
    try {
      await api.post('/api/compliance/review', {
        investigation_id: investigation.id,
        decision: reviewDecision,
        rationale: reviewRationale || 'Inspector review recorded.',
      })
      await loadInvestigation(investigation.id)
      setReviewRationale('')
      setInfoMsg('Inspector review decision saved.')
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleGeneratePdf = async () => {
    if (!investigation) return
    setLoading(true)
    setError('')
    try {
      const rtype = user?.role === 'inspector' || user?.role === 'admin' ? 'inspector_reviewed' : 'preliminary_automated'
      const rep = await api.post<any>('/api/reports/generate', {
        investigation_id: investigation.id,
        report_type: rtype,
      })
      const blob = await api.downloadBlob(rep.download_url)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${rep.report_code}.pdf`
      a.click()
      URL.revokeObjectURL(url)
      await loadInvestigation(investigation.id)
      setInfoMsg(`PDF Report ${rep.report_code} generated (SHA-256: ${rep.sha256_checksum.slice(0, 16)}...).`)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleVerifyPortalLicense = async (authority: string, detectedNumber: string, verificationStatus: 'manually_verified_portal' | 'verification_failed') => {
    if (!investigation || !detectedNumber) return
    setLoading(true)
    setError('')
    try {
      await api.post('/api/verification/official-license', {
        investigation_id: investigation.id,
        authority,
        detected_number: detectedNumber,
        verification_status: verificationStatus,
        evidence_notes: `Checked on official ${authority} portal by ${user?.email || 'reviewer'}.`,
      })
      await loadInvestigation(investigation.id)
      setInfoMsg(`${authority} portal verification status recorded.`)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Autonomous Investigation Workspace</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Guided multi-angle package evidence collection, OCR extraction, and deterministic Legal Metrology evaluation.
          </p>
        </div>
        {investigation && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => { setInvestigation(null); setSearchParams({}) }}>
              <PlusCircle className="h-3.5 w-3.5" /> New Investigation
            </Button>
            <Button size="sm" onClick={handleGeneratePdf} disabled={loading}>
              <Download className="h-3.5 w-3.5" /> Export SHA-256 PDF
            </Button>
          </div>
        )}
      </div>

      {/* Hackathon Demo Scenario Switcher */}
      <Card className="border-amber-500/30 bg-amber-500/5 p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-xs">
            <Sparkles className="h-4 w-4 text-amber-400 shrink-0" />
            <span className="font-semibold text-amber-300">Hackathon Demo Scenarios (Synthetic Labels):</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {demoScenarios.map((sc, idx) => (
              <Button
                key={sc.id}
                size="sm"
                variant={investigation?.id === sc.id ? 'primary' : 'outline'}
                onClick={() => {
                  setSearchParams({ id: String(sc.id) })
                  loadInvestigation(sc.id)
                }}
              >
                Scenario {idx + 1}: {sc.demo_scenario === 'scenario_1_passing' ? 'Passing' : sc.demo_scenario === 'scenario_2_non_compliant' ? 'Missing Decl.' : 'Quad-Layer'}
              </Button>
            ))}
            <Button
              size="sm"
              variant={presentationMode ? 'secondary' : 'ghost'}
              onClick={() => setPresentationMode((v) => !v)}
            >
              {presentationMode ? 'Hide Judge Walkthrough' : 'Judge Walkthrough'}
            </Button>
          </div>
        </div>
        {presentationMode && (
          <div className="mt-3 rounded-lg border border-amber-500/30 bg-[var(--bg-card)] p-3 text-xs text-[var(--text-secondary)]">
            <strong className="text-amber-300">Interactive Presentation Mode:</strong>{' '}
            <strong>Scenario 1</strong> demonstrates a passing food package across barcode, OCR, Legal Metrology rules & SHA-256 PDF export.{' '}
            <strong>Scenario 2</strong> shows missing MRP/Consumer Care/Expiry, autonomous evidence requests, forensic flagging & Repair Studio fixes.{' '}
            <strong>Scenario 3</strong> showcases Quad-Layer Verification catching an online quantity/origin discrepancy and receipt MRP overcharging.
          </div>
        )}
      </Card>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}
      {infoMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
          <CheckCircle2 className="h-4 w-4 shrink-0" /> {infoMsg}
        </div>
      )}

      {!investigation ? (
        <Card className="max-w-2xl space-y-4">
          <h2 className="font-display text-lg font-bold">Start New Packaged Commodity Investigation</h2>
          <form onSubmit={handleCreate} className="space-y-4">
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">Product / Investigation Title</label>
              <Input value={title} onChange={(e) => setTitle(e.target.value)} required placeholder="e.g. NutriGrain Biscuits 200g Inspection" />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Barcode / GTIN (Optional)</label>
                <Input value={barcode} onChange={(e) => setBarcode(e.target.value)} placeholder="e.g. 8901058851236" className="font-mono-tech" />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Approximate Package Shape</label>
                <Select value={packageShape} onChange={(e) => setPackageShape(e.target.value)}>
                  <option value="box">Rectangular Box</option>
                  <option value="packet">Packet</option>
                  <option value="pouch">Pouch</option>
                  <option value="bottle">Cylindrical Bottle</option>
                  <option value="can">Can</option>
                </Select>
              </div>
            </div>
            <Button type="submit" disabled={loading}>
              <ScanBarcode className="h-4 w-4" /> {loading ? 'Creating...' : 'Create Investigation & Lookup Barcode'}
            </Button>
          </form>
        </Card>
      ) : (
        <div className="space-y-6">
          {/* Investigation Header + Autonomous Agent Timeline */}
          <Card className="space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono-tech text-xs text-sky-400">{investigation.investigation_code}</span>
                  <StatusBadge status={investigation.overall_status} />
                  {investigation.is_demo && <Badge tone="warning">SYNTHETIC DEMO</Badge>}
                </div>
                <h2 className="mt-1 font-display text-xl font-bold">{investigation.title}</h2>
              </div>
              <div className="flex gap-4 text-xs">
                <div className="rounded-lg bg-[var(--bg-secondary)] px-3 py-2">
                  <div className="text-[var(--text-secondary)]">Declaration Coverage</div>
                  <div className="font-mono-tech text-base font-bold text-sky-400">{investigation.declaration_coverage}%</div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] px-3 py-2">
                  <div className="text-[var(--text-secondary)]">Avg OCR Confidence</div>
                  <div className="font-mono-tech text-base font-bold text-indigo-400">
                    {Math.round((investigation.average_ocr_confidence || 0) * 100)}%
                  </div>
                </div>
              </div>
            </div>

            {/* Autonomous Agent Timeline */}
            <div className="rounded-xl border border-sky-500/25 bg-sky-500/5 p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-sky-400">
                <Bot className="h-4 w-4" /> AUTONOMOUS AI INSPECTION AGENT
              </div>
              <div className="flex flex-wrap gap-2">
                {(investigation.agent?.timeline || []).map((st: any) => (
                  <div
                    key={st.stage}
                    className={`rounded-md px-2.5 py-1 font-mono-tech text-[11px] border ${
                      st.status === 'completed'
                        ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
                        : st.status === 'current'
                          ? 'border-sky-400 bg-sky-500/20 text-sky-300 font-bold'
                          : 'border-[var(--border-subtle)] text-[var(--text-secondary)]'
                    }`}
                  >
                    {st.stage.replace('_', ' ')}
                  </div>
                ))}
              </div>
              <div className="space-y-2">
                {(investigation.agent?.next_actions || []).map((act: any, idx: number) => (
                  <div key={idx} className="flex items-start justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-card)] p-2.5 text-xs">
                    <span>{act.message}</span>
                    {act.target_side && act.target_side !== 'receipt' && (
                      <Button size="sm" variant="outline" onClick={() => setUploadSide(act.target_side)}>
                        Select {act.target_side}
                      </Button>
                    )}
                    {act.action_type === 'run_evaluation' && (
                      <Button size="sm" onClick={handleEvaluate} disabled={loading}>Run Engine</Button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </Card>

          {/* Upload Label View + Classification + Barcode */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-7 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="font-display text-base font-bold">Package Evidence Images & OCR</h3>
                <div className="flex gap-2">
                  <Link to={`/app/digital-twin?id=${investigation.id}`}>
                    <Button size="sm" variant="outline">Open 3D Twin</Button>
                  </Link>
                  <Link to={`/app/quad-layer?id=${investigation.id}`}>
                    <Button size="sm" variant="outline"><Layers className="h-3.5 w-3.5" /> Quad-Layer</Button>
                  </Link>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <Select value={uploadSide} onChange={(e) => setUploadSide(e.target.value)}>
                  <option value="front">Front Label</option>
                  <option value="back">Back / Rear Label</option>
                  <option value="left">Left Side</option>
                  <option value="right">Right Side</option>
                  <option value="top">Top</option>
                  <option value="bottom">Bottom</option>
                </Select>
                <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="en">English + Hindi</option>
                  <option value="hi">Hindi Primary</option>
                  <option value="ta">Tamil / Indic</option>
                </Select>
                <label className="flex cursor-pointer items-center justify-center gap-2 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400">
                  <Upload className="h-3.5 w-3.5" /> Upload {uploadSide} (1 or more)
                  <input type="file" multiple accept="image/jpeg,image/png,image/webp" className="hidden" onChange={handleImageUpload} />
                </label>
              </div>

              <div className="flex items-center justify-between text-xs">
                <span className="text-[var(--text-secondary)]">Captured Views ({investigation.images?.length || 0})</span>
                <button
                  type="button"
                  onClick={() => setShowOcrBoxes((v) => !v)}
                  className="text-sky-400 hover:underline cursor-pointer"
                >
                  {showOcrBoxes ? 'Hide OCR Bounding Boxes' : 'Show OCR Bounding Boxes'}
                </button>
              </div>

              {/* Captured Images */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {(investigation.images || []).map((img: any) => {
                  const ocrForImg = (investigation.ocr_results || []).find((o: any) => o.image_id === img.id)
                  const regions = ocrForImg?.regions || []
                  return (
                    <div key={img.id} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 space-y-2">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-mono-tech uppercase text-sky-400">{img.side} View</span>
                        <Badge tone={img.is_readable ? 'success' : 'warning'}>
                          Quality: {img.quality_score}/100
                        </Badge>
                      </div>
                      <div className="relative overflow-hidden rounded-lg bg-slate-950">
                        <img src={resolveApiUrl(img.url)} alt={img.side} className="h-44 w-full object-contain" />
                        {showOcrBoxes &&
                          regions.slice(0, 12).map((reg: any, idx: number) =>
                            reg.bbox && reg.bbox.length === 4 ? (
                              <div
                                key={idx}
                                title={`${reg.text} (${Math.round((reg.confidence || 0) * 100)}%)`}
                                style={{
                                  left: `${reg.bbox[0] * 100}%`,
                                  top: `${reg.bbox[1] * 100}%`,
                                  width: `${reg.bbox[2] * 100}%`,
                                  height: `${reg.bbox[3] * 100}%`,
                                }}
                                className="absolute border border-sky-400/80 bg-sky-400/10"
                              />
                            ) : null,
                          )}
                      </div>
                      {(img.quality_metrics?.warnings || []).map((w: string, i: number) => (
                        <div key={i} className="text-[11px] text-amber-400">⚠ {w}</div>
                      ))}
                    </div>
                  )
                })}
              </div>
            </Card>

            {/* Product Classification + Barcode Metadata */}
            <Card className="lg:col-span-5 space-y-4">
              <h3 className="font-display text-base font-bold">AI Product Classification & Barcode</h3>
              {investigation.classification?.predicted_category ? (
                <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-[var(--text-secondary)]">Predicted Category</span>
                    <Badge tone="info">
                      {Math.round((investigation.classification.confidence || 0) * 100)}% Confidence
                    </Badge>
                  </div>
                  <div className="font-display text-lg font-bold">
                    {investigation.classification.confirmed_category || investigation.classification.predicted_category}
                  </div>
                  <ul className="space-y-1 text-[11px] text-[var(--text-secondary)]">
                    {(investigation.classification.supporting_evidence || []).map((ev: string, i: number) => (
                      <li key={i}>• {ev}</li>
                    ))}
                  </ul>
                  <div className="pt-2">
                    <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">Manual Category Override</label>
                    <Select
                      value={investigation.classification.confirmed_category || investigation.classification.predicted_category}
                      onChange={(e) => handleConfirmCategory(e.target.value)}
                    >
                      {[
                        'Packaged foods', 'Beverages', 'Cosmetics', 'Personal care', 'Household products',
                        'Electronic accessories', 'Stationery', 'Medicines', 'Industrial packages',
                        'Imported commodities', 'Other packaged goods',
                      ].map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </Select>
                  </div>
                </div>
              ) : (
                <div className="text-xs text-[var(--text-secondary)]">Upload a label image or run barcode lookup to classify product.</div>
              )}

              {investigation.barcode_lookup && (
                <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3.5 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech text-sky-400">{investigation.barcode_lookup.barcode}</span>
                    <Badge tone={investigation.barcode_lookup.is_simulated ? 'warning' : investigation.barcode_lookup.is_available ? 'success' : 'neutral'}>
                      {investigation.barcode_lookup.source_name}
                    </Badge>
                  </div>
                  {investigation.barcode_lookup.product_name && (
                    <div className="font-semibold">{investigation.barcode_lookup.product_name}</div>
                  )}
                  <div className="text-[var(--text-secondary)]">
                    Brand: {investigation.barcode_lookup.brand || '—'} • Qty: {investigation.barcode_lookup.quantity || '—'}
                  </div>
                </div>
              )}

              <Button className="w-full" onClick={handleEvaluate} disabled={loading}>
                <ShieldCheck className="h-4 w-4" /> Run Legal Compliance Evaluation
              </Button>

              {user?.role === 'consumer' && (
                <Button variant="outline" className="w-full" onClick={() => setShowComplaintDraft((v) => !v)}>
                  <Receipt className="h-4 w-4" /> Generate Consumer Complaint Draft
                </Button>
              )}
            </Card>
          </div>

          {showComplaintDraft && (
            <Card className="border-sky-500/30 space-y-2">
              <h3 className="font-display text-sm font-bold">Consumer Grievance / Complaint Draft (National Consumer Helpline / Legal Metrology)</h3>
              <pre className="whitespace-pre-wrap rounded-lg bg-[var(--bg-secondary)] p-3 font-mono-tech text-xs text-[var(--text-secondary)]">
{`Subject: Packaged Commodity Compliance / Pricing Grievance — ${investigation.title}
Investigation Reference: ${investigation.investigation_code} | Barcode: ${investigation.barcode || 'N/A'}
Summary of Automated Findings:
${(investigation.findings || []).filter((f: any) => f.status !== 'passed' && f.status !== 'not_applicable').map((f: any) => `- ${f.legal_reference}: ${f.explanation}`).join('\n') || 'No automated potential violations flagged.'}
${investigation.quad_comparison?.discrepancies?.length ? '\nCross-Verification Discrepancies:\n' + investigation.quad_comparison.discrepancies.map((d: any) => `- ${d.title}: ${d.detail}`).join('\n') : ''}
Note: Submitted with supporting packaging images and purchase receipt for official verification.`}
              </pre>
            </Card>
          )}

          {/* Extracted Declarations (Editable with Audit Trail) */}
          <Card className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-display text-base font-bold">Extracted Declarations (Separate from Compliance Status)</h3>
                <p className="text-xs text-[var(--text-secondary)]">Manual corrections preserve the original OCR value in audit history.</p>
              </div>
              {['manufacturer', 'inspector', 'admin'].includes(user?.role || '') && (
                <Link to={`/app/repair-studio?id=${investigation.id}`}>
                  <Button size="sm" variant="secondary">Open in Repair Studio</Button>
                </Link>
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <tr>
                    <th className="py-2 pr-4">Declaration</th>
                    <th className="py-2 pr-4">Extracted Value</th>
                    <th className="py-2 pr-4">OCR Conf.</th>
                    <th className="py-2 pr-4">Side</th>
                    <th className="py-2 text-right">Edit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {(investigation.declarations || []).map((d: any) => (
                    <tr key={d.id}>
                      <td className="py-2 pr-4 font-medium">{d.field_label}</td>
                      <td className="py-2 pr-4">
                        {editingField === d.field_key ? (
                          <div className="flex gap-2">
                            <Input value={editValue} onChange={(e) => setEditValue(e.target.value)} className="h-8 text-xs" />
                            <Button size="sm" onClick={() => handleSaveCorrection(d.field_key)}>Save</Button>
                          </div>
                        ) : (
                          <span>
                            {d.extracted_value}
                            {d.is_manually_corrected && <Badge tone="info" className="ml-2">Corrected</Badge>}
                          </span>
                        )}
                      </td>
                      <td className="py-2 pr-4 font-mono-tech">{Math.round((d.confidence || 0) * 100)}%</td>
                      <td className="py-2 pr-4 font-mono-tech uppercase">{d.source_side}</td>
                      <td className="py-2 text-right">
                        <button
                          type="button"
                          onClick={() => { setEditingField(d.field_key); setEditValue(d.extracted_value || '') }}
                          className="text-sky-400 hover:underline inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Edit3 className="h-3.5 w-3.5" /> Edit
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Evaluated Legal Rules */}
          <Card className="space-y-4">
            <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
              <h3 className="font-display text-base font-bold">Legal Metrology & Sector Compliance Findings</h3>
              <span className="text-[11px] text-amber-400">Passing evaluated checks does not certify full legal compliance.</span>
            </div>
            <div className="space-y-3">
              {(investigation.findings || []).map((f: any) => (
                <div key={f.id || f.rule_code} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono-tech text-xs text-sky-400">{f.rule_code} (v{f.rule_version})</span>
                      {f.government_authority && (
                        <Badge tone="info">{f.government_authority}</Badge>
                      )}
                      <span className="font-semibold text-sm">{f.what_was_checked}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono-tech text-[11px] text-[var(--text-secondary)]">OCR: {Math.round((f.ocr_confidence || 0) * 100)}%</span>
                      <StatusBadge status={f.status} />
                    </div>
                  </div>
                  <div className="text-xs text-[var(--text-secondary)] flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span>{f.legal_reference}</span>
                    {f.official_document_ref && (
                      <span className="font-mono-tech text-indigo-300">{f.official_document_ref}</span>
                    )}
                    {f.official_source_url && (
                      <a href={f.official_source_url} target="_blank" rel="noreferrer" className="text-sky-400 hover:underline inline-flex items-center gap-1">
                        Official Source <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] rounded-lg bg-[var(--bg-card)] p-2.5 border border-[var(--border-subtle)]">
                    <div>
                      <span className="text-[var(--text-secondary)]">Detected Declaration: </span>
                      <strong>{f.extracted_value || 'Not detected'}</strong>
                    </div>
                    <div>
                      <span className="text-[var(--text-secondary)]">Supporting Evidence: </span>
                      <span>{f.supporting_evidence || (f.evidence_image_side ? `Physical ${f.evidence_image_side} image` : 'Package record')}</span>
                    </div>
                  </div>
                  <p className="text-xs">{f.explanation}</p>
                  {f.status !== 'passed' && f.status !== 'not_applicable' && (
                    <div className="rounded-lg bg-sky-500/10 px-3 py-2 text-xs text-sky-300">
                      <strong>Suggested Corrective Action:</strong> {f.suggested_correction}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </Card>

          {/* Official Government Licence & Portal Verification */}
          {(investigation.official_licenses?.checks || []).length > 0 && (
            <Card className="border-sky-500/30 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-display text-base font-bold">Official Government Licence / Certification Verification</h3>
                <span className="text-[11px] text-amber-400">Detected licence numbers remain unverified until confirmed via official government portal</span>
              </div>
              <div className="space-y-2.5">
                {investigation.official_licenses.checks.map((lc: any) => (
                  <div key={lc.authority} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <strong className="text-sky-300">{lc.authority}</strong> — {lc.license_type}
                        <div className="font-mono-tech text-[11px] text-[var(--text-primary)] mt-0.5">
                          Detected Number: {lc.detected_number || 'Not detected on label'}
                        </div>
                      </div>
                      <Badge tone={lc.verification_status === 'manually_verified_portal' ? 'success' : lc.verification_status === 'verification_failed' ? 'danger' : 'warning'}>
                        {lc.verification_status === 'manually_verified_portal'
                          ? 'Verified via Official Portal'
                          : lc.verification_status === 'verification_failed'
                            ? 'Portal Verification Failed'
                            : lc.detected_number
                              ? 'Detected (Unverified)'
                              : 'Not Detected'}
                      </Badge>
                    </div>
                    <div className="text-[11px] text-[var(--text-secondary)]">{lc.format_note} • {lc.instructions}</div>
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <a href={lc.portal_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] text-sky-300 hover:bg-sky-500/20">
                        Open {lc.portal_name} <ExternalLink className="h-3 w-3" />
                      </a>
                      {lc.detected_number && ['inspector', 'admin', 'manufacturer'].includes(user?.role || '') && (
                        <>
                          <Button size="sm" variant="outline" onClick={() => handleVerifyPortalLicense(lc.authority, lc.detected_number, 'manually_verified_portal')} disabled={loading}>
                            Mark Portal Verified
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => handleVerifyPortalLicense(lc.authority, lc.detected_number, 'verification_failed')} disabled={loading}>
                            Mark Invalid
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Inspector Review Panel */}
          {(user?.role === 'inspector' || user?.role === 'admin') && (
            <Card className="border-indigo-500/30 space-y-4">
              <div className="flex items-center gap-2">
                <FileCheck className="h-5 w-5 text-indigo-400" />
                <h3 className="font-display text-base font-bold">Authorized Inspector Verification Decision</h3>
              </div>
              <form onSubmit={handleReviewSubmit} className="grid grid-cols-1 gap-3 sm:grid-cols-12">
                <div className="sm:col-span-4">
                  <Select value={reviewDecision} onChange={(e) => setReviewDecision(e.target.value)}>
                    <option value="confirmed_violation">Confirm Violation</option>
                    <option value="cleared">Clear / Passed Inspection</option>
                    <option value="needs_more_evidence">Request More Evidence</option>
                    <option value="rejected_finding">Reject Automated Finding</option>
                  </Select>
                </div>
                <div className="sm:col-span-6">
                  <Input
                    value={reviewRationale}
                    onChange={(e) => setReviewRationale(e.target.value)}
                    required
                    placeholder="Enter inspector verification rationale..."
                  />
                </div>
                <div className="sm:col-span-2">
                  <Button type="submit" className="w-full" disabled={loading}>Record</Button>
                </div>
              </form>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
