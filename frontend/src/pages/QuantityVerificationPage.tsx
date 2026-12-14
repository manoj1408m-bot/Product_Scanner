import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  FlaskConical,
  HelpCircle,
  History,
  Loader2,
  Package,
  Scale,
} from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { Badge, Button, Card, Input, Select } from '@/components/ui/primitives'

interface QuantityProductSummary {
  product_name?: string | null
  brand?: string | null
  barcode?: string | null
  image_url?: string | null
  declared_quantity_raw?: string | null
  declared_net_quantity?: number | null
  declared_unit?: string | null
  declaration_source?: string | null
  is_verified_declaration?: boolean
}

interface QuantityInvestigationContext {
  investigation_id: number
  investigation_code: string
  title: string
  is_demo: boolean
  demo_scenario?: string | null
  product: QuantityProductSummary
  has_measurement: boolean
  measurement_status: string
  latest_measurement: any | null
  measurements_history: any[]
}

const VALID_UNITS = new Set(['g', 'kg', 'ml', 'L', 'units', 'pcs'])

function statusTone(status?: string): 'success' | 'danger' | 'warning' | 'neutral' | 'info' {
  if (status === 'Within Tolerance') return 'success'
  if (status === 'Outside Tolerance') return 'danger'
  if (status === 'Needs Verification' || status === 'Measurement Required') return 'warning'
  if (status === 'Not Applicable') return 'neutral'
  return 'info'
}

export const QuantityVerificationPage: React.FC = () => {
  const [investigations, setInvestigations] = useState<any[]>([])
  const [investigationId, setInvestigationId] = useState('')
  const [loadingContext, setLoadingContext] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [context, setContext] = useState<QuantityInvestigationContext | null>(null)
  const [standaloneHistory, setStandaloneHistory] = useState<any[]>([])

  // Form inputs (never pre-seeded with hardcoded weights/instruments)
  const [declaredQty, setDeclaredQty] = useState('')
  const [unit, setUnit] = useState('g')
  const [declarationSource, setDeclarationSource] = useState('')
  const [isVerifiedDecl, setIsVerifiedDecl] = useState(false)
  const [grossWeight, setGrossWeight] = useState('')
  const [tareWeight, setTareWeight] = useState('')
  const [directNet, setDirectNet] = useState('')
  const [measurementBasis, setMeasurementBasis] = useState<'auto' | 'volumetric' | 'gravimetric' | 'count'>('auto')
  const [density, setDensity] = useState('')
  const [instrument, setInstrument] = useState('')
  const [uncertainty, setUncertainty] = useState('')

  const [result, setResult] = useState<any>(null)
  const [error, setError] = useState('')

  // Monotonic sequence guard to drop stale out-of-order responses when rapidly switching investigations
  const fetchSeqRef = useRef(0)

  const clearMeasurementInputs = () => {
    setDeclaredQty('')
    setUnit('g')
    setDeclarationSource('')
    setIsVerifiedDecl(false)
    setGrossWeight('')
    setTareWeight('')
    setDirectNet('')
    setMeasurementBasis('auto')
    setDensity('')
    setInstrument('')
    setUncertainty('')
    setResult(null)
    setError('')
  }

  const applySavedMeasurementToForm = (m: any) => {
    setDeclaredQty(m.declared_net_quantity != null ? String(m.declared_net_quantity) : '')
    setUnit(VALID_UNITS.has(m.measurement_unit) ? m.measurement_unit : 'g')
    setGrossWeight(m.measured_gross_weight != null ? String(m.measured_gross_weight) : '')
    setTareWeight(m.packaging_tare_weight != null ? String(m.packaging_tare_weight) : '')
    // Populate directNet if no gross/tare weights were used
    if (m.measured_gross_weight == null && m.packaging_tare_weight == null && m.measured_net_weight != null) {
      setDirectNet(String(m.measured_net_weight))
    } else {
      setDirectNet('')
    }
    setInstrument(m.instrument_details && m.instrument_details !== 'Not specified' ? String(m.instrument_details) : '')
    setUncertainty(m.measurement_uncertainty != null ? String(m.measurement_uncertainty) : '')
    setDensity(m.volume_density_g_per_ml != null ? String(m.volume_density_g_per_ml) : '')
    if (m.measurement_basis === 'gravimetric' || m.measurement_basis === 'volumetric' || m.measurement_basis === 'count') {
      setMeasurementBasis(m.measurement_basis)
    } else {
      setMeasurementBasis('auto')
    }
    setResult(m)
  }

  useEffect(() => {
    api.get<any[]>('/api/investigations').then(setInvestigations).catch(() => {})
    api.get<any[]>('/api/quantity/standalone/history').then(setStandaloneHistory).catch(() => {})
  }, [])

  const handleInvestigationChange = async (nextId: string) => {
    const seq = ++fetchSeqRef.current
    setInvestigationId(nextId)
    setContext(null)
    clearMeasurementInputs()

    if (!nextId) {
      setLoadingContext(false)
      api
        .get<any[]>('/api/quantity/standalone/history')
        .then((rows) => {
          if (seq === fetchSeqRef.current) setStandaloneHistory(rows)
        })
        .catch(() => {})
      return
    }

    setLoadingContext(true)
    try {
      const ctx = await api.get<QuantityInvestigationContext>(`/api/quantity/investigation/${nextId}`)
      if (seq !== fetchSeqRef.current) return // Ignore delayed response from previous selection

      setContext(ctx)
      const p = ctx.product || {}
      const resolvedUnit = p.declared_unit && VALID_UNITS.has(p.declared_unit) ? p.declared_unit : 'g'

      setDeclarationSource(p.declaration_source || '')
      setIsVerifiedDecl(Boolean(p.is_verified_declaration))

      if (ctx.latest_measurement) {
        applySavedMeasurementToForm(ctx.latest_measurement)
        // Prefer product's resolved unit/declared quantity if latest record lacked declared quantity
        if (p.declared_net_quantity != null && ctx.latest_measurement.declared_net_quantity == null) {
          setDeclaredQty(String(p.declared_net_quantity))
          setUnit(resolvedUnit)
        }
      } else {
        // No physical measurements yet — populate ONLY product declaration and keep scale inputs blank
        setDeclaredQty(p.declared_net_quantity != null ? String(p.declared_net_quantity) : '')
        setUnit(resolvedUnit)
        if (resolvedUnit === 'ml' || resolvedUnit === 'L') {
          setMeasurementBasis('volumetric')
        } else if (resolvedUnit === 'units' || resolvedUnit === 'pcs') {
          setMeasurementBasis('count')
        } else {
          setMeasurementBasis('gravimetric')
        }
        setResult(null)
      }
    } catch (err: any) {
      if (seq !== fetchSeqRef.current) return
      setError(err?.message || 'Failed to retrieve investigation quantity details.')
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoadingContext(false)
      }
    }
  }

  // Invalidate previous evaluation whenever any measurement input changes
  const invalidateCalculation = () => {
    if (result !== null) setResult(null)
    if (error) setError('')
  }

  const isLiquidUnit = unit === 'ml' || unit === 'L'
  const isCountUnit = unit === 'units' || unit === 'pcs'
  const effectiveBasis =
    measurementBasis !== 'auto'
      ? measurementBasis
      : isLiquidUnit
        ? 'volumetric'
        : isCountUnit
          ? 'count'
          : 'gravimetric'

  const validateClientInputs = (): string | null => {
    const dq = Number(declaredQty)
    if (!declaredQty.trim() || Number.isNaN(dq) || dq <= 0) {
      return 'Declared net quantity must be a positive number greater than zero.'
    }
    if (!VALID_UNITS.has(unit)) {
      return 'Please select a valid unit (g, kg, ml, L, units, pcs).'
    }

    const hasGross = grossWeight.trim() !== ''
    const hasTare = tareWeight.trim() !== ''
    const hasDirect = directNet.trim() !== ''

    if (!hasDirect && (!hasGross || !hasTare)) {
      return 'Physical measurement required: enter both Gross & Tare weights, or enter Direct Net measurement.'
    }

    const gVal = hasGross ? Number(grossWeight) : null
    const tVal = hasTare ? Number(tareWeight) : null
    const dVal = hasDirect ? Number(directNet) : null

    if (gVal !== null && (Number.isNaN(gVal) || gVal < 0)) return 'Gross weight cannot be negative.'
    if (tVal !== null && (Number.isNaN(tVal) || tVal < 0)) return 'Tare weight cannot be negative.'
    if (dVal !== null && (Number.isNaN(dVal) || dVal < 0)) return 'Direct net measurement cannot be negative.'

    if (gVal !== null && tVal !== null && tVal > gVal) {
      return 'Packaging tare weight cannot exceed gross weight.'
    }

    const uVal = uncertainty.trim() !== '' ? Number(uncertainty) : null
    if (uVal !== null && (Number.isNaN(uVal) || uVal < 0)) {
      return 'Measurement uncertainty cannot be negative.'
    }

    if (gVal !== null && tVal !== null && dVal !== null) {
      const calcNet = Number((gVal - tVal).toFixed(4))
      const tol = Math.max(0.05, uVal ?? 0)
      if (Math.abs(dVal - calcNet) > tol) {
        return `Contradictory measurements: Direct Net (${dVal} ${unit}) does not match Gross - Tare (${calcNet} ${unit}).`
      }
    }

    if (density.trim() !== '') {
      const densVal = Number(density)
      if (Number.isNaN(densVal) || densVal <= 0) {
        return 'Documented liquid density (g/ml) must be greater than zero.'
      }
    }

    return null
  }

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')

    const clientErr = validateClientInputs()
    if (clientErr) {
      setError(clientErr)
      return
    }

    const activeInvId = investigationId ? Number(investigationId) : null
    if (activeInvId !== null && context && context.investigation_id !== activeInvId) {
      setError('Investigation context mismatch detected. Reloading selected investigation.')
      return
    }

    setSubmitting(true)
    try {
      const payload: Record<string, any> = {
        investigation_id: activeInvId,
        product_identifier: context?.product?.barcode || undefined,
        declared_net_quantity: Number(declaredQty),
        declaration_source: declarationSource || 'Manual entry',
        measurement_unit: unit,
        measurement_basis: effectiveBasis,
        instrument_details: instrument.trim() || undefined,
        measurement_uncertainty: uncertainty.trim() !== '' ? Number(uncertainty) : undefined,
        volume_density_g_per_ml: density.trim() !== '' ? Number(density) : undefined,
      }
      if (grossWeight.trim() !== '' && tareWeight.trim() !== '') {
        payload.measured_gross_weight = Number(grossWeight)
        payload.packaging_tare_weight = Number(tareWeight)
      }
      if (directNet.trim() !== '') {
        payload.measured_net_weight = Number(directNet)
      }

      const res = await api.post<any>('/api/quantity/verify', payload)
      // Ensure the selected investigation didn't change while waiting for POST response
      if ((investigationId ? Number(investigationId) : null) !== activeInvId) return

      setResult(res)

      if (activeInvId !== null) {
        const refreshed = await api.get<QuantityInvestigationContext>(`/api/quantity/investigation/${activeInvId}`)
        if ((investigationId ? Number(investigationId) : null) === activeInvId) {
          setContext(refreshed)
        }
      } else {
        const rows = await api.get<any[]>('/api/quantity/standalone/history')
        setStandaloneHistory(rows)
      }
    } catch (err: any) {
      setError(err?.message || 'Quantity verification failed.')
    } finally {
      setSubmitting(false)
    }
  }

  const activeHistory = investigationId ? context?.measurements_history || [] : standaloneHistory
  const productInfo = context?.product

  return (
    <div className="space-y-6">
      <div>
        <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
        <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Physical Quantity Verification</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Dynamic investigation-linked quantity verification against Legal Metrology (Packaged Commodities) Rules, 2011 First Schedule tolerances.
        </p>
      </div>

      {/* SECTION 1: Selected Product Information Card */}
      {context && productInfo && (
        <Card className="bg-[var(--bg-card)] space-y-2">
          <div className="font-mono-tech text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
            Section 1 — Selected Investigation
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <div className="h-16 w-16 shrink-0 overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] flex items-center justify-center">
              {productInfo.image_url ? (
                <img
                  src={resolveApiUrl(productInfo.image_url)}
                  alt={productInfo.product_name || 'Product'}
                  className="h-full w-full object-contain"
                />
              ) : (
                <Package className="h-7 w-7 text-[var(--text-secondary)]" />
              )}
            </div>

            <div className="min-w-0 flex-1 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="info" className="font-mono-tech">
                  {context.investigation_code} (ID #{context.investigation_id})
                </Badge>
                <Badge tone={statusTone(context.measurement_status)}>{context.measurement_status}</Badge>
                {context.is_demo && <Badge tone="warning">Demo Scenario</Badge>}
                {!productInfo.is_verified_declaration && productInfo.declared_net_quantity != null && (
                  <Badge tone="warning">Unverified online reference</Badge>
                )}
              </div>

              <div className="font-display text-base font-bold text-[var(--text-primary)] truncate">
                {productInfo.product_name || context.title}
              </div>

              <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-[var(--text-secondary)]">
                <span>
                  Brand: <strong className="text-[var(--text-primary)]">{productInfo.brand || 'Unavailable'}</strong>
                </span>
                <span>
                  Barcode:{' '}
                  <strong className="font-mono-tech text-[var(--text-primary)]">
                    {productInfo.barcode || 'Not linked'}
                  </strong>
                </span>
                <span>
                  Declared Qty:{' '}
                  <strong className="font-mono-tech text-sky-400">
                    {productInfo.declared_net_quantity != null
                      ? `${productInfo.declared_net_quantity} ${productInfo.declared_unit || ''}`
                      : 'Not yet declared'}
                  </strong>
                </span>
                <span>
                  Declaration Source:{' '}
                  <strong className="text-[var(--text-primary)]">
                    {productInfo.declaration_source || 'Unavailable'}
                  </strong>
                </span>
              </div>
            </div>
          </div>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Section 2 Physical Measurement Input Form */}
        <Card className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="font-mono-tech text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                Section 2 — Physical Measurement
              </div>
              <div className="flex items-center gap-2 font-display text-base font-semibold mt-0.5">
                <Scale className="h-4 w-4 text-sky-400" /> Measurement Input
              </div>
            </div>
            {loadingContext && (
              <span className="inline-flex items-center gap-1.5 text-xs text-sky-400">
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading investigation...
              </span>
            )}
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
              {error}
            </div>
          )}

          {context && !context.has_measurement && !loadingContext && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200 flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
              <span>
                <strong>Physical measurement required.</strong> No scale or volumetric measurement has been recorded for{' '}
                {context.investigation_code} yet. Enter actual measured values below.
              </span>
            </div>
          )}

          <form onSubmit={handleVerify} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                Link to Investigation (Optional)
              </label>
              <Select
                value={investigationId}
                onChange={(e) => handleInvestigationChange(e.target.value)}
                aria-label="Link to Investigation"
              >
                <option value="">Standalone Measurement</option>
                {investigations.map((i) => (
                  <option key={i.id} value={String(i.id)}>
                    {i.investigation_code} — {i.title}
                  </option>
                ))}
              </Select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <div className="mb-1 flex items-center justify-between gap-1">
                  <label className="text-xs text-[var(--text-secondary)]">Declared Net Quantity</label>
                  {declarationSource && (
                    <span
                      className={`text-[10px] ${isVerifiedDecl ? 'text-emerald-400' : 'text-amber-400'}`}
                      title={declarationSource}
                    >
                      {isVerifiedDecl ? 'Physical label' : 'Online/Ref'}
                    </span>
                  )}
                </div>
                <Input
                  type="number"
                  step="any"
                  min="0.001"
                  placeholder="Enter declared quantity"
                  value={declaredQty}
                  onChange={(e) => {
                    setDeclaredQty(e.target.value)
                    invalidateCalculation()
                  }}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Unit</label>
                <Select
                  value={unit}
                  onChange={(e) => {
                    const u = e.target.value
                    setUnit(u)
                    setMeasurementBasis(u === 'ml' || u === 'L' ? 'volumetric' : u === 'units' || u === 'pcs' ? 'count' : 'gravimetric')
                    invalidateCalculation()
                  }}
                  aria-label="Measurement Unit"
                >
                  <option value="g">Grams (g)</option>
                  <option value="kg">Kilograms (kg)</option>
                  <option value="ml">Millilitres (ml)</option>
                  <option value="L">Litres (L)</option>
                  <option value="units">Number of Units (units)</option>
                  <option value="pcs">Pieces (pcs)</option>
                </Select>
              </div>
            </div>

            {isLiquidUnit && (
              <div className="rounded-lg border border-sky-500/30 bg-sky-500/5 p-3 space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-300">
                  <FlaskConical className="h-3.5 w-3.5" /> Liquid Volume Verification Basis
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">Measurement Method</label>
                    <Select
                      value={effectiveBasis}
                      onChange={(e) => {
                        setMeasurementBasis(e.target.value as any)
                        invalidateCalculation()
                      }}
                    >
                      <option value="volumetric">Volumetric Cylinder / Pipette ({unit})</option>
                      <option value="gravimetric">Gravimetric Scale (g) + Density</option>
                    </Select>
                  </div>
                  {effectiveBasis === 'gravimetric' && (
                    <div>
                      <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                        Documented Density (g/ml)
                      </label>
                      <Input
                        type="number"
                        step="0.001"
                        min="0.01"
                        placeholder="e.g. 1.03 (required for g -> ml)"
                        value={density}
                        onChange={(e) => {
                          setDensity(e.target.value)
                          invalidateCalculation()
                        }}
                      />
                    </div>
                  )}
                </div>
              </div>
            )}

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                  Gross Weight {effectiveBasis === 'gravimetric' && isLiquidUnit ? '(g)' : `(${unit})`}
                </label>
                <Input
                  type="number"
                  step="any"
                  min="0"
                  placeholder="Enter gross"
                  value={grossWeight}
                  onChange={(e) => {
                    setGrossWeight(e.target.value)
                    invalidateCalculation()
                  }}
                  disabled={!!directNet.trim() || isCountUnit}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                  Tare Weight {effectiveBasis === 'gravimetric' && isLiquidUnit ? '(g)' : `(${unit})`}
                </label>
                <Input
                  type="number"
                  step="any"
                  min="0"
                  placeholder="Enter tare"
                  value={tareWeight}
                  onChange={(e) => {
                    setTareWeight(e.target.value)
                    invalidateCalculation()
                  }}
                  disabled={!!directNet.trim() || isCountUnit}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                  {isCountUnit ? 'Counted Units' : 'Or Direct Net'}
                </label>
                <Input
                  type="number"
                  step={isCountUnit ? '1' : 'any'}
                  min="0"
                  placeholder={isCountUnit ? `Count (${unit})` : 'Optional'}
                  value={directNet}
                  onChange={(e) => {
                    setDirectNet(e.target.value)
                    invalidateCalculation()
                  }}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Instrument Details</label>
                <Input
                  placeholder="e.g. Calibrated Class-II Scale #SC-14"
                  value={instrument}
                  onChange={(e) => {
                    setInstrument(e.target.value)
                    invalidateCalculation()
                  }}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                  Measurement Uncertainty (± {unit})
                </label>
                <Input
                  type="number"
                  step="any"
                  min="0"
                  placeholder="Optional (e.g. 0.5)"
                  value={uncertainty}
                  onChange={(e) => {
                    setUncertainty(e.target.value)
                    invalidateCalculation()
                  }}
                />
              </div>
            </div>

            <Button type="submit" disabled={submitting || loadingContext}>
              {submitting ? 'Calculating & Saving...' : 'Calculate Discrepancy & Tolerance'}
            </Button>
          </form>
        </Card>

        {/* Right: Section 3 Dynamic Tolerance Evaluation Result */}
        <Card className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="font-mono-tech text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                Section 3 — Tolerance Evaluation
              </div>
              <h2 className="font-display text-base font-semibold mt-0.5">Tolerance Evaluation Result</h2>
            </div>
            {result?.evaluation_status && (
              <Badge tone={statusTone(result.evaluation_status)}>{result.evaluation_status}</Badge>
            )}
          </div>

          {result ? (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4">
                <div>
                  <div className="text-xs text-[var(--text-secondary)]">
                    Preliminary Legal Metrology Evaluation
                    {result.created_at ? ` • Saved ${String(result.created_at).slice(0, 19).replace('T', ' ')} UTC` : ''}
                  </div>
                  <div className="mt-1 font-display text-lg font-bold">
                    {result.evaluation_status ||
                      (result.is_within_tolerance ? 'Within Tolerance' : 'Outside Tolerance')}
                  </div>
                </div>
                {result.evaluation_status === 'Within Tolerance' || result.is_within_tolerance === true ? (
                  <CheckCircle2 className="h-7 w-7 shrink-0 text-emerald-400" />
                ) : result.evaluation_status === 'Outside Tolerance' || result.is_within_tolerance === false ? (
                  <AlertTriangle className="h-7 w-7 shrink-0 text-rose-400" />
                ) : (
                  <HelpCircle className="h-7 w-7 shrink-0 text-amber-400" />
                )}
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs font-mono-tech">
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Declared Quantity</div>
                  <div className="text-base font-bold">
                    {result.declared_net_quantity} {result.measurement_unit}
                    {result.declared_base_value != null && result.measurement_unit !== result.base_unit
                      ? ` (${result.declared_base_value} ${result.base_unit})`
                      : ''}
                  </div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Actual Measured Quantity</div>
                  <div className="text-base font-bold">
                    {result.actual_net_quantity != null
                      ? `${result.actual_net_quantity} ${result.base_unit}`
                      : 'Verification Required'}
                  </div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">
                    {Number(result.quantity_shortage) > 0
                      ? 'Quantity Shortage'
                      : Number(result.quantity_shortage) < 0
                        ? 'Quantity Excess'
                        : 'Discrepancy'}
                  </div>
                  <div
                    className={`text-base font-bold ${
                      Number(result.quantity_shortage) > 0
                        ? 'text-rose-400'
                        : Number(result.quantity_shortage) < 0
                          ? 'text-emerald-400'
                          : 'text-[var(--text-primary)]'
                    }`}
                  >
                    {result.actual_net_quantity != null
                      ? `${Math.abs(Number(result.quantity_shortage ?? 0))} ${result.base_unit} (${
                          Number(result.quantity_shortage) > 0 ? '-' : Number(result.quantity_shortage) < 0 ? '+' : ''
                        }${Math.abs(Number(result.shortage_percentage ?? result.percentage_difference ?? 0))}%)`
                      : 'Pending'}
                  </div>
                </div>
                <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[var(--text-secondary)]">Applicable Permissible Error (MPE)</div>
                  <div className="text-base font-bold text-sky-400">
                    {result.applicable_tolerance != null
                      ? `± ${result.applicable_tolerance} ${result.base_unit}`
                      : 'Not Applicable'}
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 space-y-1.5 text-xs">
                <div>
                  <span className="text-[var(--text-secondary)]">Measurement Uncertainty: </span>
                  <strong className="font-mono-tech">
                    {result.measurement_uncertainty != null
                      ? `± ${result.measurement_uncertainty} ${result.measurement_unit}`
                      : 'Not specified'}
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Applicable Government Rule: </span>
                  <strong>{result.applicable_rule}</strong>
                </div>
                {result.measurement_evidence && (
                  <div>
                    <span className="text-[var(--text-secondary)]">Measurement Evidence: </span>
                    <span>{result.measurement_evidence}</span>
                  </div>
                )}
                {result.instrument_details && (
                  <div>
                    <span className="text-[var(--text-secondary)]">Instrument: </span>
                    <span>{result.instrument_details}</span>
                  </div>
                )}
              </div>

              <p className="text-[11px] text-[var(--text-secondary)]">{result.disclaimer}</p>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border-subtle)] bg-[var(--bg-secondary)]/50 p-4 text-xs text-[var(--text-secondary)] space-y-1">
              <div className="font-semibold text-[var(--text-primary)]">
                {context ? `Ready to evaluate ${context.investigation_code}` : 'Standalone or Investigation Verification'}
              </div>
              <p>
                {context && !context.has_measurement
                  ? 'No physical measurement recorded for this product yet. Enter measured scale/volumetric values and click "Calculate Discrepancy & Tolerance".'
                  : 'Select an investigation or enter standalone measurements to evaluate Legal Metrology First Schedule MPE tolerance. Physical weights are never estimated from product images or barcodes.'}
              </p>
            </div>
          )}

          {/* Recorded Measurements History for Selected Investigation or Standalone */}
          {activeHistory.length > 0 && (
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <History className="h-3.5 w-3.5 text-sky-400" />
                Saved Measurements ({activeHistory.length})
              </div>
              <div className="space-y-1.5 max-h-40 overflow-y-auto">
                {activeHistory.map((m: any) => (
                  <button
                    key={m.measurement_id || m.id}
                    type="button"
                    onClick={() => applySavedMeasurementToForm(m)}
                    className="w-full text-left rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-card)] px-2.5 py-2 text-[11px] hover:border-sky-400/50 transition-colors flex flex-wrap items-center justify-between gap-2"
                  >
                    <span className="font-mono-tech">
                      Declared {m.declared_net_quantity} {m.measurement_unit} • Actual{' '}
                      {m.actual_net_quantity ?? m.measured_net_weight} {m.base_unit || m.measurement_unit}
                    </span>
                    <Badge tone={statusTone(m.evaluation_status)}>{m.evaluation_status || 'Saved'}</Badge>
                  </button>
                ))}
              </div>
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
