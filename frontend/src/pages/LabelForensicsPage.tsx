import React, { useEffect, useState } from 'react'
import { AlertTriangle, Eye, Upload } from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { Badge, Card, Select } from '@/components/ui/primitives'

export const LabelForensicsPage: React.FC = () => {
  const [investigations, setInvestigations] = useState<any[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [imageUrl, setImageUrl] = useState('')
  const [findings, setFindings] = useState<any[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.get<any[]>('/api/investigations').then((list) => {
      setInvestigations(list)
      const s2 = list.find((i) => i.demo_scenario === 'scenario_2_non_compliant') || list[0]
      if (s2) setSelectedId(String(s2.id))
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (!selectedId) return
    api.get<any>(`/api/investigations/${selectedId}`).then((d) => {
      setFindings(d.forensics || [])
      const backOrFront = (d.images || []).find((i: any) => i.side === 'back') || d.images?.[0]
      setImageUrl(backOrFront ? resolveApiUrl(backOrFront.url) : '')
    }).catch(() => {})
  }, [selectedId])

  const handleUploadAnalyze = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setLoading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await api.post<any>('/api/forensics/analyze', fd)
      setImageUrl(resolveApiUrl(res.image_url))
      setFindings(res.findings || [])
    } finally {
      setLoading(false)
      e.target.value = ''
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">AI Label Forensic Analysis</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            OpenCV Error Level Analysis (ELA), rectangular over-sticker detection, glare, and glyph irregularity indicators.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="sm:w-72">
            {investigations.map((i) => (
              <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
            ))}
          </Select>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-sky-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400">
            <Upload className="h-3.5 w-3.5" /> {loading ? 'Analyzing...' : 'Analyze Custom Label'}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={handleUploadAnalyze} />
          </label>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7 space-y-3">
          <div className="font-display text-sm font-bold">Annotated Evidence View</div>
          <div className="relative overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-slate-950">
            {imageUrl ? (
              <div className="relative">
                <img src={imageUrl} alt="Forensic label" className="w-full object-contain max-h-[420px]" />
                {findings.map((fr, idx) =>
                  fr.bbox && fr.bbox.length === 4 ? (
                    <div
                      key={idx}
                      style={{
                        left: `${fr.bbox[0] * 100}%`,
                        top: `${fr.bbox[1] * 100}%`,
                        width: `${fr.bbox[2] * 100}%`,
                        height: `${fr.bbox[3] * 100}%`,
                      }}
                      className="absolute border-2 border-rose-500 bg-rose-500/10 pointer-events-none"
                    >
                      <span className="inline-block max-w-full rounded-br bg-rose-600/95 px-1.5 py-0.5 font-mono-tech text-[10px] leading-tight text-white break-words">
                        {fr.indicator_type} ({Math.round((fr.confidence || 0) * 100)}%)
                      </span>
                    </div>
                  ) : null,
                )}
              </div>
            ) : (
              <div className="flex h-64 items-center justify-center text-xs text-[var(--text-secondary)]">
                Select an investigation or upload a package image for OpenCV forensic inspection.
              </div>
            )}
          </div>
        </Card>

        <Card className="lg:col-span-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <Eye className="h-5 w-5 text-sky-400" /> Forensic Indicators ({findings.length})
            </div>
            <Badge tone="warning">Potential Findings Only</Badge>
          </div>
          {findings.length === 0 ? (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-4 text-xs text-emerald-400">
              No strong over-stickering, ELA anomalies, or severe glare indicators detected on this image.
            </div>
          ) : (
            <div className="space-y-3">
              {findings.map((fr, idx) => (
                <div key={idx} className="rounded-xl border border-amber-500/30 bg-[var(--bg-secondary)] p-3.5 text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech font-bold text-amber-400 uppercase">{fr.indicator_type}</span>
                    <Badge tone="warning">{Math.round((fr.confidence || 0) * 100)}% Signal</Badge>
                  </div>
                  <p>{fr.description}</p>
                  <div className="text-sky-300">
                    <strong>Next Inspection Step:</strong> {fr.recommended_next_step}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="flex items-start gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-[11px] text-[var(--text-secondary)]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
            Forensic results are computer-vision heuristics and remain potential findings until manually verified by an inspector.
          </div>
        </Card>
      </div>
    </div>
  )
}
