import React, { useState } from 'react'
import {
  AlertTriangle,
  BookmarkPlus,
  Building2,
  Camera,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  Info,
  Leaf,
  Package,
  Scale,
  ShieldAlert,
  Tag,
} from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { Badge, Button, Card } from '@/components/ui/primitives'

type TabKey =
  | 'overview'
  | 'pricing'
  | 'ingredients'
  | 'nutrition'
  | 'manufacturer'
  | 'batch'
  | 'compliance'
  | 'sources'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'overview', label: 'Overview' },
  { key: 'pricing', label: 'Pricing' },
  { key: 'ingredients', label: 'Ingredients' },
  { key: 'nutrition', label: 'Nutrition' },
  { key: 'manufacturer', label: 'Manufacturer' },
  { key: 'batch', label: 'Batch Info' },
  { key: 'compliance', label: 'Compliance' },
  { key: 'sources', label: 'Data Sources' },
]

function ProvenanceBadge({ status }: { status?: string }) {
  switch (status) {
    case 'database_verified':
      return <Badge tone="info">Database verified</Badge>
    case 'manufacturer_provided':
      return <Badge tone="success">Manufacturer provided</Badge>
    case 'physical_label_detected':
      return <Badge tone="success">Physical label detected</Badge>
    case 'previously_verified':
      return <Badge tone="info">Previously verified</Badge>
    case 'conflicting_information':
      return <Badge tone="warning">Conflicting information</Badge>
    case 'requires_label_verification':
      return <Badge tone="warning">Requires label verification</Badge>
    default:
      return <Badge tone="neutral">Information unavailable</Badge>
  }
}

export const ProductProfilePanel: React.FC<{
  profile: any
  compliancePreview?: any
  searchTelemetry?: any
  processingTimeMs?: number
  capturedImageUrl?: string
  onCaptureLabel?: () => void
  onSavedToKb?: (msg: string) => void
}> = ({ profile, compliancePreview, searchTelemetry, processingTimeMs, capturedImageUrl, onCaptureLabel, onSavedToKb }) => {
  const { user } = useAuth()
  const [activeTab, setActiveTab] = useState<TabKey>('overview')
  const [activeImage, setActiveImage] = useState<'front' | 'ingredients' | 'nutrition'>('front')
  const [savingKb, setSavingKb] = useState(false)
  const [kbMsg, setKbMsg] = useState('')
  const [kbErr, setKbErr] = useState('')

  if (!profile) return null

  const basic = profile.basic || {}
  const pricing = profile.pricing || {}
  const mfg = profile.manufacturer || {}
  const food = profile.food || {}
  const batch = profile.batch || {}
  const prov = profile.field_provenance || {}
  const conflicts: any[] = profile.conflicts || []
  const sources: any[] = profile.sources || []

  const imageChoices = [
    { key: 'front' as const, label: 'Front', url: basic.image_front_url },
    { key: 'ingredients' as const, label: 'Ingredients', url: basic.image_ingredients_url },
    { key: 'nutrition' as const, label: 'Nutrition', url: basic.image_nutrition_url },
  ].filter((x) => !!x.url)

  const currentImgUrl =
    (activeImage === 'ingredients' && basic.image_ingredients_url) ||
    (activeImage === 'nutrition' && basic.image_nutrition_url) ||
    basic.image_front_url ||
    (capturedImageUrl ? resolveApiUrl(capturedImageUrl) : null)

  const handleSaveKb = async () => {
    setSavingKb(true)
    setKbMsg('')
    setKbErr('')
    try {
      const res = await api.post<any>('/api/products/save', {
        barcode: basic.barcode,
        product_name: basic.product_name,
        brand: basic.brand,
        category: basic.category,
        subcategory: basic.subcategory,
        variant: basic.variant,
        package_type: basic.package_type,
        net_quantity: basic.net_quantity,
        reference_mrp: pricing.reference_mrp_numeric,
        pricing_source: pricing.pricing_source,
        price_record_date: pricing.price_record_date,
        manufacturer_name: mfg.manufacturer_name,
        manufacturer_address: mfg.manufacturer_address,
        packer_details: mfg.packer_details,
        importer_details: mfg.importer_details,
        country_of_origin: mfg.country_of_origin,
        consumer_care_number: mfg.consumer_care_number,
        consumer_care_email: mfg.consumer_care_email,
        official_website: mfg.official_website,
        ingredients_text: food.ingredients_text,
        nutriments: food.nutriments,
        allergens: food.allergens,
        veg_non_veg: food.veg_non_veg,
        fssai_license: food.fssai_license,
        image_front_url: basic.image_front_url,
        image_ingredients_url: basic.image_ingredients_url,
        image_nutrition_url: basic.image_nutrition_url,
        sources: sources.map((s) => s.provider).filter(Boolean),
        batch_number: batch.batch_number,
        manufacturing_date: batch.manufacturing_date,
        expiry_date: batch.expiry_date,
      })
      const msg = `Saved ${res.product_name} (${res.barcode}) to NIYAM 360 Knowledge Base.`
      setKbMsg(msg)
      onSavedToKb?.(msg)
    } catch (e: any) {
      setKbErr(e.message || 'Unable to save product to Knowledge Base.')
    } finally {
      setSavingKb(false)
    }
  }

  const handleCatalogImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setKbMsg('')
    setKbErr('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await api.post<any>('/api/products/catalog/import', fd)
      setKbMsg(`Imported ${res.imported_count} catalog product(s) (${res.error_count} errors).`)
    } catch (err: any) {
      setKbErr(err.message || 'Catalog import failed.')
    }
    e.target.value = ''
  }

  const canImportCatalog = user && ['manufacturer', 'inspector', 'admin'].includes(user.role)

  return (
    <Card className="space-y-5 border-sky-500/30">
      {/* Top Product Hero Header */}
      <div className="grid grid-cols-1 gap-5 md:grid-cols-12">
        {/* Large Product Image */}
        <div className="md:col-span-4 space-y-2">
          <div className="flex h-56 items-center justify-center overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-slate-950 p-2">
            {currentImgUrl ? (
              <img src={currentImgUrl} alt={basic.product_name} className="max-h-full max-w-full object-contain rounded" />
            ) : (
              <div className="flex flex-col items-center text-center text-xs text-slate-500">
                <Package className="mb-2 h-10 w-10 text-slate-600" />
                No database product image available
              </div>
            )}
          </div>
          {imageChoices.length > 1 && (
            <div className="flex gap-1.5">
              {imageChoices.map((ic) => (
                <button
                  key={ic.key}
                  type="button"
                  onClick={() => setActiveImage(ic.key)}
                  className={`flex-1 rounded border px-2 py-1 text-[11px] cursor-pointer ${
                    activeImage === ic.key ? 'border-sky-400 bg-sky-500/15 text-sky-300' : 'border-[var(--border-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  {ic.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Core Identity & Quick Summary */}
        <div className="md:col-span-8 flex flex-col justify-between space-y-3">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              {profile.identified ? (
                <Badge tone="success">
                  <CheckCircle2 className="h-3 w-3" /> Product Identified
                </Badge>
              ) : (
                <Badge tone="warning">
                  <Info className="h-3 w-3" /> Product Not Yet Identified
                </Badge>
              )}
              {basic.barcode && (
                <Badge tone="info" className="font-mono-tech">
                  {basic.barcode_format || 'GTIN'}: {basic.barcode}
                </Badge>
              )}
              {food.veg_non_veg && (
                <Badge tone={food.veg_non_veg === 'Vegetarian' ? 'success' : 'danger'}>
                  <Leaf className="h-3 w-3" /> {food.veg_non_veg}
                </Badge>
              )}
              {conflicts.length > 0 && (
                <Badge tone="warning">
                  <AlertTriangle className="h-3 w-3" /> {conflicts.length} Source Conflict(s)
                </Badge>
              )}
            </div>

            <h2 className="font-display text-2xl font-bold leading-snug">{basic.product_name}</h2>
            <div className="text-xs text-[var(--text-secondary)]">
              Brand: <strong className="text-[var(--text-primary)]">{basic.brand || 'Unavailable'}</strong> • Category:{' '}
              <strong className="text-[var(--text-primary)]">{basic.category}</strong>
              {basic.subcategory ? ` (${basic.subcategory})` : ''}
              {basic.variant ? ` • Variant: ${basic.variant}` : ''}
            </div>
          </div>

          {/* 4 Quick Highlights */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Reference MRP</div>
              <div className="mt-0.5 font-mono-tech font-bold text-sky-400">
                {pricing.printed_package_mrp || pricing.reference_mrp || 'Unavailable'}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Net Quantity</div>
              <div className="mt-0.5 font-mono-tech font-bold">{basic.net_quantity || 'Unavailable'}</div>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Country of Origin</div>
              <div className="mt-0.5 font-semibold truncate">{mfg.country_of_origin || 'Unavailable'}</div>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Sources Matched</div>
              <div className="mt-0.5 font-mono-tech font-bold text-indigo-400">{sources.length}</div>
            </div>
          </div>

          {/* Search API Configuration Error Alert (when unconfigured) */}
          {searchTelemetry && searchTelemetry.configured === false && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200 space-y-1">
              <div className="font-semibold flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-rose-400" /> Live Internet Search API Not Configured
              </div>
              <div>{searchTelemetry.configuration_error}</div>
              {searchTelemetry.setup_guide && (
                <div className="text-[11px] text-rose-200/80">{searchTelemetry.setup_guide}</div>
              )}
            </div>
          )}

          {/* Compliance Banner when barcode-only */}
          {profile.compliance_banner && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
              <span>{profile.compliance_banner}</span>
              {onCaptureLabel && (
                <Button size="sm" variant="outline" onClick={onCaptureLabel}>
                  <Camera className="h-3.5 w-3.5" /> Scan Physical Label
                </Button>
              )}
            </div>
          )}

          {/* Knowledge Base Save & Catalog Import */}
          <div className="flex flex-wrap items-center gap-2">
            {profile.identified && basic.barcode && (
              <Button size="sm" variant="secondary" onClick={handleSaveKb} disabled={savingKb}>
                <BookmarkPlus className="h-3.5 w-3.5" /> {savingKb ? 'Saving...' : 'Save Verified Product to Knowledge Base'}
              </Button>
            )}
            {canImportCatalog && (
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs hover:border-sky-400">
                <FileSpreadsheet className="h-3.5 w-3.5 text-sky-400" /> Import Manufacturer Catalog (CSV/JSON)
                <input type="file" accept=".csv,.json" className="hidden" onChange={handleCatalogImport} />
              </label>
            )}
          </div>
          {kbMsg && <div className="text-xs text-emerald-400">{kbMsg}</div>}
          {kbErr && <div className="text-xs text-rose-400">{kbErr}</div>}
        </div>
      </div>

      {/* Expandable / Switchable Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-[var(--border-subtle)] pb-2">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setActiveTab(t.key)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer transition ${
              activeTab === t.key
                ? 'bg-sky-500 text-slate-950 font-semibold'
                : 'text-[var(--text-secondary)] hover:bg-slate-800/50 hover:text-[var(--text-primary)]'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div className="text-xs">
        {activeTab === 'overview' && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {[
              ['Product Name', basic.product_name, prov.product_name?.status],
              ['Brand', basic.brand || 'Unavailable', prov.brand?.status],
              ['Category / Subcategory', `${basic.category}${basic.subcategory ? ` • ${basic.subcategory}` : ''}`, prov.category?.status],
              ['Package Type', basic.package_type || 'Unavailable', prov.package_type?.status],
              ['GTIN-14 Normalized', basic.gtin_14 || 'Unavailable', basic.gtin_14 ? 'database_verified' : 'information_unavailable'],
              ['Net Quantity', basic.net_quantity || 'Unavailable', prov.net_quantity?.status],
            ].map(([lbl, val, st]) => (
              <div key={String(lbl)} className="flex items-center justify-between gap-2 rounded-lg bg-[var(--bg-secondary)] p-3">
                <div>
                  <div className="text-[11px] text-[var(--text-secondary)]">{lbl}</div>
                  <div className="font-medium mt-0.5">{val}</div>
                </div>
                <ProvenanceBadge status={st as string} />
              </div>
            ))}
          </div>
        )}

        {activeTab === 'pricing' && (
          <div className="space-y-3">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Tag className="h-4 w-4 text-sky-400" />
                <span>{pricing.status_message}</span>
              </div>
              {pricing.unit_sale_price && (
                <Badge tone="info" className="font-mono-tech">Est. USP: {pricing.unit_sale_price}</Badge>
              )}
            </div>
            {(pricing.price_records || []).length > 0 ? (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {pricing.price_records.map((pr: any, i: number) => (
                  <div key={i} className="rounded-lg bg-[var(--bg-secondary)] p-3 flex justify-between items-center gap-2">
                    <div className="min-w-0">
                      <div className="font-semibold">{pr.type}</div>
                      <div className="text-[11px] text-[var(--text-secondary)] truncate">
                        {pr.source} • {pr.date}
                      </div>
                      {pr.url && (
                        <a href={pr.url} target="_blank" rel="noreferrer" className="text-[11px] text-sky-400 hover:underline truncate block">
                          {pr.url}
                        </a>
                      )}
                    </div>
                    <div className="font-mono-tech text-base font-bold text-sky-400 shrink-0">{pr.amount_inr}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-[var(--text-secondary)]">Reference MRP unavailable. Scan the printed MRP for exact verification.</div>
            )}
          </div>
        )}

        {activeTab === 'ingredients' && (
          <div className="space-y-3">
            <div className="rounded-lg bg-[var(--bg-secondary)] p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold">Ingredients List</span>
                <ProvenanceBadge status={prov.ingredients_text?.status} />
              </div>
              <p className="leading-relaxed">{food.ingredients_text || 'Unavailable — scan the rear ingredients panel.'}</p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                <div className="text-[11px] text-[var(--text-secondary)]">Allergens</div>
                <div className="mt-1 font-medium">{food.allergens || 'Not specified'}</div>
              </div>
              <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                <div className="text-[11px] text-[var(--text-secondary)]">Dietary Declaration</div>
                <div className="mt-1 font-medium">{food.veg_non_veg || 'Not specified'}</div>
              </div>
              <div className="rounded-lg bg-[var(--bg-secondary)] p-3">
                <div className="text-[11px] text-[var(--text-secondary)]">FSSAI License Info</div>
                <div className="mt-1 font-mono-tech font-medium">{food.fssai_license || 'Scan physical label'}</div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'nutrition' && (
          <div className="space-y-3">
            {food.nutriments && Object.keys(food.nutriments).length > 0 ? (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {Object.entries(food.nutriments).map(([k, v]) => (
                  <div key={k} className="rounded-lg bg-[var(--bg-secondary)] p-3">
                    <div className="text-[11px] text-[var(--text-secondary)] capitalize">{k.replace(/_/g, ' ')} (per 100g/ml)</div>
                    <div className="mt-1 font-mono-tech text-sm font-bold text-sky-400">{String(v)}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-lg bg-[var(--bg-secondary)] p-4 text-[var(--text-secondary)] flex items-center gap-2">
                <Scale className="h-4 w-4" /> {food.nutritional_summary || 'Nutritional table unavailable in database. Scan the rear nutritional panel.'}
              </div>
            )}
          </div>
        )}

        {activeTab === 'manufacturer' && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {[
              ['Manufacturer Name', mfg.manufacturer_name, prov.manufacturer_name?.status],
              ['Manufacturer Address', mfg.manufacturer_address, prov.manufacturer_address?.status],
              ['Packer Details', mfg.packer_details, prov.packer_details?.status],
              ['Importer Details', mfg.importer_details, prov.importer_details?.status],
              ['Country of Origin', mfg.country_of_origin, prov.country_of_origin?.status],
              ['Consumer Care Phone / Email', [mfg.consumer_care_number, mfg.consumer_care_email].filter(Boolean).join(' | '), prov.consumer_care_number?.status],
              ['Official Website', mfg.official_website, mfg.official_website ? 'database_verified' : 'information_unavailable'],
            ].map(([lbl, val, st]) => (
              <div key={String(lbl)} className="flex items-center justify-between gap-2 rounded-lg bg-[var(--bg-secondary)] p-3">
                <div className="min-w-0">
                  <div className="text-[11px] text-[var(--text-secondary)] flex items-center gap-1">
                    <Building2 className="h-3 w-3" /> {lbl}
                  </div>
                  <div className="mt-0.5 font-medium truncate">{val || 'Unavailable'}</div>
                </div>
                <ProvenanceBadge status={st as string} />
              </div>
            ))}
          </div>
        )}

        {activeTab === 'batch' && (
          <div className="space-y-3">
            <div className="rounded-lg bg-[var(--bg-secondary)] p-3 text-[11px] text-[var(--text-secondary)]">
              Batch Source: <strong className="text-sky-400">{batch.source}</strong>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {[
                ['Batch / Lot No.', batch.batch_number],
                ['Manufacturing Date', batch.manufacturing_date],
                ['Packing Date', batch.packing_date],
                ['Expiry Date', batch.expiry_date],
                ['Best-Before Date', batch.best_before_date],
              ].map(([lbl, val]) => (
                <div key={String(lbl)} className="rounded-lg bg-[var(--bg-secondary)] p-3">
                  <div className="text-[11px] text-[var(--text-secondary)]">{lbl}</div>
                  <div className="mt-1 font-mono-tech font-medium">{val || 'Unavailable'}</div>
                </div>
              ))}
            </div>
          </div>
        )}

        {activeTab === 'compliance' && (
          <div className="space-y-3">
            {compliancePreview ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="font-semibold flex items-center gap-1.5">
                    <ShieldAlert className="h-4 w-4 text-sky-400" /> Legal Metrology Physical Label Checks
                  </span>
                  <Badge tone={compliancePreview.overall_status === 'passed_evaluated_checks' ? 'success' : 'warning'}>
                    Coverage: {compliancePreview.declaration_coverage}%
                  </Badge>
                </div>
                <div className="space-y-2 max-h-56 overflow-y-auto">
                  {(compliancePreview.findings || [])
                    .filter((f: any) => f.status !== 'not_applicable')
                    .map((f: any) => (
                      <div key={f.rule_code} className="flex items-start justify-between gap-2 rounded-lg bg-[var(--bg-secondary)] p-2.5">
                        <div>
                          <div className="font-semibold">{f.what_was_checked}</div>
                          <div className="text-[11px] text-[var(--text-secondary)]">{f.legal_reference} — {f.explanation}</div>
                        </div>
                        <Badge tone={f.status === 'passed' ? 'success' : f.status === 'potential_violation' ? 'danger' : 'warning'}>
                          {f.status.replace(/_/g, ' ')}
                        </Badge>
                      </div>
                    ))}
                </div>
                <p className="text-[11px] text-[var(--text-secondary)]">{compliancePreview.disclaimer}</p>
              </>
            ) : (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-amber-200">
                Product identified via barcode database. Physical label compliance has not yet been verified — scan or upload the physical package label to verify mandatory declarations.
              </div>
            )}
          </div>
        )}

        {activeTab === 'sources' && (
          <div className="space-y-3">
            {searchTelemetry && (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold">
                    Search Engine: {searchTelemetry.configured ? searchTelemetry.provider_display : 'Not Configured'}
                  </span>
                  {typeof processingTimeMs === 'number' && (
                    <span className="font-mono-tech text-[11px] text-sky-400">
                      Total Discovery Time: {processingTimeMs} ms
                    </span>
                  )}
                </div>
                {(searchTelemetry.queries_executed || []).length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {searchTelemetry.queries_executed.map((q: any, i: number) => (
                      <Badge key={i} tone={q.error ? 'warning' : 'info'} className="font-mono-tech">
                        {q.query} ({q.results_count})
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            )}

            {sources.length > 0 ? (
              <div className="space-y-2">
                {sources.map((s, idx) => (
                  <div key={idx} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--bg-secondary)] p-3">
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="font-semibold flex items-center gap-1.5">
                        <Database className="h-3.5 w-3.5 text-sky-400 shrink-0" /> {s.website_name || s.provider}
                      </div>
                      {s.url && (
                        <a href={s.url} target="_blank" rel="noreferrer" className="block truncate text-[11px] text-sky-400 hover:underline">
                          {s.url}
                        </a>
                      )}
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        {s.attribution || 'Verified provider record'}
                        {(s.retrieved_fields || []).length > 0 ? ` • Fields: ${s.retrieved_fields.join(', ')}` : ''}
                        {s.last_updated ? ` • Updated: ${String(s.last_updated).slice(0, 19).replace('T', ' ')}` : ''}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {s.exact_barcode_match && <Badge tone="success">Exact GTIN Match</Badge>}
                      <ProvenanceBadge status={s.verification_status} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-[var(--text-secondary)]">No external product database or web records matched yet.</div>
            )}

            {conflicts.length > 0 && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 space-y-2">
                <div className="font-semibold text-amber-300">Conflicting Values Across Sources</div>
                {conflicts.map((c, idx) => (
                  <div key={idx} className="text-[11px]">
                    <strong className="capitalize">{c.field.replace(/_/g, ' ')}:</strong>{' '}
                    {c.values.map((v: any) => `${v.value} (${v.source})`).join(' vs ')}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
