import React, { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Cpu, Scale } from 'lucide-react'
import { api } from '@/lib/api'
import { Button, Card, Input, Select } from '@/components/ui/primitives'

export const QuantityVerificationPage: React.FC = () => {
  const [investigations, setInvestigations] = useState<any[]>([])
  const [investigationId, setInvestigationId] = useState('')
  const [declaredQty, setDeclaredQty] = useState('200')
  const [unit, setUnit] = useState('g')
  const [grossWeight, setGrossWeight] = useState('212')
  const [tareWeight, setTareWeight] = useState('15')
  const [directNet, setDirectNet] = useState('')
  const [instrument, setInstrument] = useState('Calibrated Class-II Digital Scale')
  const [uncertainty, setUncertainty] = useState('0.5')
  const [result, setResult] = useState<any>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get<any[]>('/api/investigations').then(setInvestigations).catch(() => {})
  }, [])

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      const payload: any = {
        investigation_id: investigationId ? Number(investigationId) : null,
        declared_net_quantity: Number(declaredQty),
        measurement_unit: unit,
        instrument_details: instrument,
        measurement_uncertainty: Number(uncertainty) || 0.5,
      }
      if (directNet) {
        payload.measured_net_weight = Number(directNet)
      } else {
        payload.measured_gross_weight = Number(grossWeight)
        payload.packaging_tare_weight = Number(tareWeight)
      }
      const res = await api.post<any>('/api/quantity/verify', payload)
      setResult(res)
    } catch (err: any) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Physical Quantity Verification</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Compare declared net quantity against physical scale measurements using Legal Metrology First Schedule MPE tolerances.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-6 space-y-4">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <Scale className="h-5 w-5 text-sky-400" /> Measurement Input
          </div>
          {error && <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>}
          <form onSubmit={handleVerify} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">Link to Investigation (Optional)</label>
              <Select value={investigationId} onChange={(e) => setInvestigationId(e.target.value)}>
                <option value="">Standalone Measurement</option>
                {investigations.map((i) => (
                  <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
                ))}
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Declared Net Quantity</label>
                <Input type="number" step="0.01" value={declaredQty} onChange={(e) => setDeclaredQty(e.target.value)} required />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Unit</label>
                <Select value={unit} onChange={(e) => setUnit(e.target.value)}>
                  <option value="g">Grams (g)</option>
                  <option value="kg">Kilograms (kg)</option>
                  <option value="ml">Milliliters (ml)</option>
                  <option value="l">Liters (l)</option>
                </Select>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Gross Weight</label>
                <Input type="number" step="0.01" value={grossWeight} onChange={(e) => setGrossWeight(e.target.value)} disabled={!!directNet} />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Tare Weight</label>
                <Input type="number" step="0.01" value={tareWeight} onChange={(e) => setTareWeight(e.target.value)} disabled={!!directNet} />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Or Direct Net</label>
                <Input type="number" step="0.01" value={directNet} onChange={(e) => setDirectNet(e.target.value)} placeholder="Optional" />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Instrument Details</label>
                <Input value={instrument} onChange={(e) => setInstrument(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Uncertainty (±)</label>
                <Input type="number" step="0.1" value={uncertainty} onChange={(e) => setUncertainty(e.target.value)} />
              </div>
            </div>
            <Button type="submit">Calculate Discrepancy & Tolerance</Button>
          </form>
        </Card>

        <Card className="lg:col-span-6 space-y-4">
          <h2 className="font-display text-base font-bold">Tolerance Evaluation Result</h2>
          {result ? (
            <div className="space-y-4">
              <div className="flex items-center justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4">
                <div>
                  <div className="text-xs text-[var(--text-secondary)]">Preliminary Assessment</div>
                  <div className="mt-1 font-display text-lg font-bold">
                    {result.is_within_tolerance ? 'Within Permissible MPE Tolerance' : 'Potential Short-Quantity Discrepancy'}
                  </div>
                </div>
                {result.is_within_tolerance ? (
                  <CheckCircle2 className="h-7 w-7 text-emerald-400" />
                ) : (
                  <AlertTriangle className="h-7 w-7 text-rose-400" />
                )}
              </div>
              <div className="grid grid-cols-2 gap-3 text-xs font-mono-tech">
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Declared Net</div>
                  <div className="text-base font-bold">{result.declared_base_value} {result.base_unit}</div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Measured Net</div>
                  <div className="text-base font-bold">{result.measured_base_value} {result.base_unit}</div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Difference</div>
                  <div className={`text-base font-bold ${result.absolute_difference < 0 ? 'text-amber-400' : 'text-emerald-400'}`}>
                    {result.absolute_difference} {result.base_unit} ({result.percentage_difference}%)
                  </div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Applicable MPE Tolerance</div>
                  <div className="text-base font-bold text-sky-400">± {result.applicable_tolerance} {result.base_unit}</div>
                </div>
              </div>
              <p className="text-xs text-[var(--text-secondary)]">{result.disclaimer}</p>
            </div>
          ) : (
            <div className="text-xs text-[var(--text-secondary)]">
              Enter declared and measured weights to compute Legal Metrology First Schedule tolerance. Never estimates weight from photographs.
            </div>
          )}

          <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-3.5 text-xs space-y-1">
            <div className="flex items-center gap-2 font-semibold text-indigo-300">
              <Cpu className="h-4 w-4" /> Hardware Bridge Readiness
            </div>
            <p className="text-[var(--text-secondary)]">
              Supports manual entry without hardware. Architecture is ready for optional Bluetooth weighing scales, ESP32, and HX711 load-cell telemetry integration.
            </p>
          </div>
        </Card>
      </div>
    </div>
  )
}
