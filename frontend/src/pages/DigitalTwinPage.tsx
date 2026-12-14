import React, { Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Box, Info } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Card, Select, StatusBadge } from '@/components/ui/primitives'
import type { TwinAnnotation } from '@/components/three/ProductDigitalTwin3D'

const ProductDigitalTwin3D = lazy(() =>
  import('@/components/three/ProductDigitalTwin3D').then((m) => ({ default: m.ProductDigitalTwin3D })),
)

export const DigitalTwinPage: React.FC = () => {
  const [searchParams] = useSearchParams()
  const [investigations, setInvestigations] = useState<any[]>([])
  const [selectedId, setSelectedId] = useState(searchParams.get('id') || '')
  const [detail, setDetail] = useState<any>(null)
  const [shapeOverride, setShapeOverride] = useState<'box' | 'bottle' | 'can' | 'pouch' | 'packet'>('box')
  const [selectedAnn, setSelectedAnn] = useState<TwinAnnotation | null>(null)

  useEffect(() => {
    api.get<any[]>('/api/investigations').then((list) => {
      setInvestigations(list)
      if (!selectedId && list.length > 0) setSelectedId(String(list[0].id))
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (!selectedId) return
    api.get<any>(`/api/investigations/${selectedId}`).then((d) => {
      setDetail(d)
      setShapeOverride((d.package_shape || 'box') as any)
      setSelectedAnn(null)
    }).catch(() => {})
  }, [selectedId])

  const annotations: TwinAnnotation[] = useMemo(() => {
    if (!detail) return []
    const decls: any[] = detail.declarations || []
    const findings: any[] = detail.findings || []

    const list: TwinAnnotation[] = decls.map((d) => {
      const related = findings.find((f) =>
        (f.what_was_checked || '').toLowerCase().includes(d.field_key.split('_')[0]),
      )
      const status: TwinAnnotation['status'] =
        related?.status === 'potential_violation'
          ? 'potential_violation'
          : related?.status === 'manual_review_required' || related?.status === 'missing_evidence'
            ? 'needs_review'
            : 'passed'

      return {
        id: `decl-${d.id}`,
        field_key: d.field_key,
        label: d.field_label,
        value: d.extracted_value,
        side: d.source_side || 'front',
        status,
        rule_code: related?.rule_code || 'LM-PC-2011',
        confidence: d.confidence,
        explanation: related?.explanation || 'Extracted from captured label view.',
        suggested_correction: related?.suggested_correction || 'Verified.',
      }
    })

    // Add missing/violation pins on back face
    findings
      .filter((f) => f.status === 'potential_violation' || f.status === 'missing_evidence')
      .forEach((f, idx) => {
        list.push({
          id: `viol-${f.id || idx}`,
          field_key: f.rule_code,
          label: `Missing: ${f.rule_code}`,
          value: f.extracted_value || null,
          side: 'back',
          status: f.status === 'potential_violation' ? 'potential_violation' : 'needs_review',
          rule_code: f.rule_code,
          confidence: f.ocr_confidence,
          explanation: f.explanation,
          suggested_correction: f.suggested_correction,
        })
      })

    return list
  }, [detail])

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
          <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Product Digital Twin</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Inspect captured package surfaces and field-level compliance annotations by face.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="sm:w-72">
            {investigations.map((i) => (
              <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
            ))}
          </Select>
          <Select value={shapeOverride} onChange={(e) => setShapeOverride(e.target.value as any)} className="w-36">
            <option value="box">Box</option>
            <option value="packet">Packet</option>
            <option value="pouch">Pouch</option>
            <option value="bottle">Bottle</option>
            <option value="can">Can</option>
          </Select>
        </div>
      </div>

      <div className="flex flex-wrap gap-3 text-xs">
        <Badge tone="success">Green: Passed Check</Badge>
        <Badge tone="danger">Red: Potential Violation</Badge>
        <Badge tone="warning">Yellow: Needs Review / Missing</Badge>
        <Badge tone="neutral">Grey: Not Captured</Badge>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <Suspense fallback={<Card className="flex h-[440px] items-center justify-center text-sm">Loading 3D Twin...</Card>}>
            <ProductDigitalTwin3D
              shape={shapeOverride}
              images={detail?.images || []}
              annotations={annotations}
              selectedId={selectedAnn?.id || null}
              onSelectAnnotation={setSelectedAnn}
            />
          </Suspense>
        </div>

        <Card className="lg:col-span-4 space-y-4">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <Box className="h-5 w-5 text-sky-400" /> Evidence Annotation Inspector
          </div>
          {selectedAnn ? (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono-tech text-sky-400">{selectedAnn.rule_code}</span>
                <StatusBadge status={selectedAnn.status} />
              </div>
              <div className="font-display text-lg font-bold">{selectedAnn.label}</div>
              <div className="rounded-lg bg-[var(--bg-secondary)] p-3 font-mono-tech">
                {selectedAnn.value || 'Not detected on captured views'}
              </div>
              <div className="text-[var(--text-secondary)]">
                Package Side: <strong className="uppercase">{selectedAnn.side}</strong> • Confidence:{' '}
                <strong>{Math.round((selectedAnn.confidence || 0) * 100)}%</strong>
              </div>
              <p>{selectedAnn.explanation}</p>
              <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-sky-300">
                <strong>Suggested Correction:</strong> {selectedAnn.suggested_correction}
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-12 text-center text-xs text-[var(--text-secondary)]">
              <Info className="mb-2 h-6 w-6 text-sky-400" />
              Click any colored evidence pin on the 3D package (or in 2D fallback) to inspect extracted values, applicable rules, and corrective steps.
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
