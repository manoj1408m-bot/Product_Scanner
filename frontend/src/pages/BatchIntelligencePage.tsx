import React, { useEffect, useState } from 'react'
import { AlertTriangle, Fingerprint, GitBranch } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Card } from '@/components/ui/primitives'

export const BatchIntelligencePage: React.FC = () => {
  const [products, setProducts] = useState<any[]>([])
  const [selectedIdx, setSelectedIdx] = useState(0)

  useEffect(() => {
    api.get<any[]>('/api/batches').then(setProducts).catch(() => {})
  }, [])

  const prod = products[selectedIdx]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Batch Evolution Intelligence</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Track packaging versions, MRP shifts, net quantity changes, and digital fingerprints across observed batches.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {products.map((p, idx) => (
          <button
            key={p.product_id}
            type="button"
            onClick={() => setSelectedIdx(idx)}
            className={`rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer transition ${
              selectedIdx === idx
                ? 'border-sky-400 bg-sky-500/15 text-sky-300'
                : 'border-[var(--border-subtle)] bg-[var(--bg-card)] text-[var(--text-secondary)]'
            }`}
          >
            {p.name} ({p.batches?.length || 0} batches)
          </button>
        ))}
      </div>

      {prod && (
        <div className="space-y-6">
          <Card className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-mono-tech text-xs text-sky-400">BARCODE: {prod.barcode || 'N/A'}</span>
                <h2 className="font-display text-xl font-bold">{prod.name}</h2>
                <div className="text-xs text-[var(--text-secondary)]">{prod.brand} • {prod.category} • {prod.manufacturer_name}</div>
              </div>
              <Badge tone="info"><GitBranch className="h-3.5 w-3.5" /> {prod.batches?.length || 0} Batch Version(s)</Badge>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {(prod.batches || []).map((b: any) => (
                <div key={b.id} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tech text-sm font-bold text-sky-400">Batch {b.batch_number}</span>
                    <Badge tone={b.anomaly_flags?.length ? 'warning' : 'success'}>
                      {b.observations_count} Observation(s)
                    </Badge>
                  </div>
                  <div className="grid grid-cols-2 gap-2 pt-1 font-mono-tech text-[11px]">
                    <div>Mfd: {b.manufacturing_date || '—'}</div>
                    <div>Exp: {b.expiry_date || '—'}</div>
                    <div>MRP: {b.declared_mrp ? `₹${b.declared_mrp}` : 'Missing'}</div>
                    <div>Net Qty: {b.declared_net_quantity || '—'}</div>
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">Address: {b.manufacturer_address || '—'}</div>
                  {(b.anomaly_flags || []).map((flag: string, i: number) => (
                    <div key={i} className="flex items-start gap-1.5 rounded bg-amber-500/10 p-2 text-amber-300">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {flag}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </Card>

          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-display text-sm font-bold">
                <Fingerprint className="h-4 w-4 text-indigo-400" /> Observation Digital Fingerprints
              </div>
              <span className="text-[11px] text-[var(--text-secondary)]">{prod.fingerprint_disclaimer}</span>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              {(prod.fingerprints || []).map((fp: any, idx: number) => (
                <div key={idx} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 font-mono-tech text-[11px]">
                  <div className="text-sky-400 truncate">FP: {fp.fingerprint_hash}</div>
                  <div className="text-[var(--text-secondary)]">Batch: {fp.batch_number} • pHash: {fp.perceptual_hash || '—'}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
