import React, { useEffect, useState } from 'react'
import { FlaskConical, Play } from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { Badge, Button, Card } from '@/components/ui/primitives'

const MUTATION_OPTIONS = [
  { id: 'missing_mrp', label: 'Missing MRP' },
  { id: 'missing_quantity', label: 'Missing Net Quantity' },
  { id: 'incorrect_unit_formatting', label: 'Incorrect Unit Formatting (oz)' },
  { id: 'missing_manufacturer', label: 'Missing Manufacturer Details' },
  { id: 'missing_consumer_care', label: 'Missing Consumer Care' },
  { id: 'artificial_blur', label: 'Artificial Blur' },
  { id: 'glare_simulation', label: 'Glare Simulation' },
  { id: 'rotation', label: 'Label Rotation (12°)' },
  { id: 'altered_text', label: 'Over-Stickered / Altered MRP' },
]

export const StressLabPage: React.FC = () => {
  const [selected, setSelected] = useState<string[]>(['missing_mrp', 'incorrect_unit_formatting'])
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<any>(null)
  const [history, setHistory] = useState<any[]>([])

  const loadHistory = () => {
    api.get<any[]>('/api/stress-tests/history').then(setHistory).catch(() => {})
  }

  useEffect(() => {
    loadHistory()
  }, [])

  const toggleMutation = (id: string) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const runStressTest = async () => {
    setRunning(true)
    try {
      const res = await api.post<any>('/api/stress-tests/run', { mutations: selected })
      setResult(res)
      loadHistory()
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Compliance Stress Testing Laboratory</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Generate synthetic labels with controlled errors and run them through the real OCR, quality gate, and legal validation pipelines.
        </p>
      </div>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <FlaskConical className="h-5 w-5 text-sky-400" /> Controlled Mutation Matrix
          </div>
          <Button onClick={runStressTest} disabled={running}>
            <Play className="h-4 w-4" /> {running ? 'Running Real Pipeline...' : 'Run Synthetic Stress Test'}
          </Button>
        </div>
        <div className="flex flex-wrap gap-2">
          {MUTATION_OPTIONS.map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => toggleMutation(m.id)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer transition ${
                selected.includes(m.id)
                  ? 'border-sky-400 bg-sky-500/20 text-sky-300'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-[var(--text-secondary)]'
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>
      </Card>

      {result && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-8">
            {[
              ['OCR CER', `${(result.ocr_cer * 100).toFixed(1)}%`],
              ['Field Prec.', `${(result.field_precision * 100).toFixed(0)}%`],
              ['Field Recall', `${(result.field_recall * 100).toFixed(0)}%`],
              ['Class. Match', result.classification_correct ? 'PASS' : 'MISS'],
              ['Viol. Prec.', `${(result.violation_precision * 100).toFixed(0)}%`],
              ['Viol. Recall', `${(result.violation_recall * 100).toFixed(0)}%`],
              ['FPR / FNR', `${(result.false_positive_rate * 100).toFixed(0)}% / ${(result.false_negative_rate * 100).toFixed(0)}%`],
              ['Time', `${result.processing_time_ms} ms`],
            ].map(([k, v]) => (
              <Card key={k} className="p-3">
                <div className="text-[11px] text-[var(--text-secondary)]">{k}</div>
                <div className="mt-1 font-mono-tech text-base font-bold text-sky-400">{v}</div>
              </Card>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-display text-sm font-bold">Generated Synthetic Label</span>
                <Badge tone="warning">SYNTHETIC BENCHMARK</Badge>
              </div>
              <img
                src={resolveApiUrl(result.synthetic_image_url)}
                alt="Synthetic stress test label"
                className="w-full rounded-lg border border-[var(--border-subtle)]"
              />
            </Card>
            <Card className="lg:col-span-7 space-y-3">
              <h3 className="font-display text-sm font-bold">Ground Truth vs. Detected Output</h3>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 text-xs">
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3 space-y-1">
                  <div className="font-semibold text-emerald-400">Ground Truth Expected Violations</div>
                  <div className="font-mono-tech">{(result.ground_truth?.expected_violations || []).join(', ') || 'None'}</div>
                  <div className="pt-2 font-semibold text-slate-300">Ground Truth Fields</div>
                  <pre className="whitespace-pre-wrap font-mono-tech text-[11px] text-[var(--text-secondary)]">
                    {JSON.stringify(result.ground_truth?.fields, null, 2)}
                  </pre>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3 space-y-1">
                  <div className="font-semibold text-sky-400">Detected Pipeline Violations</div>
                  <div className="font-mono-tech">{(result.detected_output?.detected_violations || []).join(', ') || 'None'}</div>
                  <div className="pt-2 font-semibold text-slate-300">Detected Fields</div>
                  <pre className="whitespace-pre-wrap font-mono-tech text-[11px] text-[var(--text-secondary)]">
                    {JSON.stringify(result.detected_output?.fields, null, 2)}
                  </pre>
                </div>
              </div>
            </Card>
          </div>
        </div>
      )}

      {history.length > 0 && (
        <Card className="space-y-3">
          <h2 className="font-display text-sm font-bold">Recent Stress Test Runs</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                <tr>
                  <th className="py-2 pr-4">Run Code</th>
                  <th className="py-2 pr-4">Mutations</th>
                  <th className="py-2 pr-4">OCR CER</th>
                  <th className="py-2 pr-4">Field P / R</th>
                  <th className="py-2 pr-4">Viol. P / R</th>
                  <th className="py-2 text-right">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {history.map((h) => (
                  <tr key={h.id}>
                    <td className="py-2 pr-4 font-mono-tech text-sky-400">{h.run_code}</td>
                    <td className="py-2 pr-4">{(h.selected_mutations || []).join(', ')}</td>
                    <td className="py-2 pr-4 font-mono-tech">{(h.ocr_cer * 100).toFixed(1)}%</td>
                    <td className="py-2 pr-4 font-mono-tech">{Math.round(h.field_precision * 100)}% / {Math.round(h.field_recall * 100)}%</td>
                    <td className="py-2 pr-4 font-mono-tech">{Math.round(h.violation_precision * 100)}% / {Math.round(h.violation_recall * 100)}%</td>
                    <td className="py-2 text-right font-mono-tech">{h.processing_time_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  )
}
