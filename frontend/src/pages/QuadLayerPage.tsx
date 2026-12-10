import React, { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Globe, Layers, Receipt, Trash2, Upload } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, Input, Select } from '@/components/ui/primitives'

export const QuadLayerPage: React.FC = () => {
  const [searchParams] = useSearchParams()
  const [investigations, setInvestigations] = useState<any[]>([])
  const [selectedId, setSelectedId] = useState<string>(searchParams.get('id') || '')
  const [invDetail, setInvDetail] = useState<any>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  // E-commerce form
  const [platform, setPlatform] = useState('')
  const [listingUrl, setListingUrl] = useState('')
  const [productTitle, setProductTitle] = useState('')
  const [listedMrp, setListedMrp] = useState('')
  const [listedSell, setListedSell] = useState('')
  const [listedQty, setListedQty] = useState('')
  const [listedOrigin, setListedOrigin] = useState('')

  // Receipt manual form
  const [retailer, setRetailer] = useState('')
  const [recDesc, setRecDesc] = useState('')
  const [recQty, setRecQty] = useState('1')
  const [recUnitPrice, setRecUnitPrice] = useState('')
  const [recTotal, setRecTotal] = useState('')

  const loadList = async () => {
    const list = await api.get<any[]>('/api/investigations')
    setInvestigations(list)
    if (!selectedId && list.length > 0) {
      const demo3 = list.find((i) => i.demo_scenario === 'scenario_3_quad_layer') || list[0]
      setSelectedId(String(demo3.id))
    }
  }

  const loadDetail = async (id: string) => {
    if (!id) return
    const d = await api.get<any>(`/api/investigations/${id}`)
    setInvDetail(d)
  }

  useEffect(() => {
    loadList().catch(() => {})
  }, [])

  useEffect(() => {
    if (selectedId) loadDetail(selectedId).catch(() => {})
  }, [selectedId])

  const submitListing = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr('')
    setMsg('')
    try {
      await api.post('/api/verification/listing', {
        investigation_id: Number(selectedId),
        platform_name: platform || 'Online Marketplace',
        listing_url: listingUrl || null,
        product_title: productTitle || null,
        listed_mrp: listedMrp ? Number(listedMrp) : null,
        listed_selling_price: listedSell ? Number(listedSell) : null,
        listed_net_quantity: listedQty || null,
        listed_country_of_origin: listedOrigin || null,
      })
      await loadDetail(selectedId)
      setMsg('E-commerce evidence added and Quad-Layer matrix updated.')
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const submitReceipt = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr('')
    setMsg('')
    try {
      await api.post('/api/verification/receipt', {
        investigation_id: Number(selectedId),
        retailer_name: retailer || 'Retail Store',
        product_description: recDesc || invDetail?.title,
        quantity: Number(recQty) || 1,
        unit_price: recUnitPrice ? Number(recUnitPrice) : null,
        total_amount: recTotal ? Number(recTotal) : null,
      })
      await loadDetail(selectedId)
      setMsg('Purchase receipt added (sensitive PII redacted automatically).')
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const uploadReceiptFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !selectedId) return
    setErr('')
    try {
      const fd = new FormData()
      fd.append('investigation_id', selectedId)
      fd.append('quantity', recQty || '1')
      if (recUnitPrice) fd.append('unit_price', recUnitPrice)
      fd.append('file', file)
      await api.post('/api/verification/receipt/upload', fd)
      await loadDetail(selectedId)
      setMsg('Receipt OCR extracted and PII redacted.')
    } catch (errObj: any) {
      setErr(errObj.message)
    }
    e.target.value = ''
  }

  const deleteReceipt = async (recId: number) => {
    try {
      await api.delete(`/api/verification/receipt/${recId}`)
      await loadDetail(selectedId)
      setMsg('Purchase receipt removed.')
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const quad = invDetail?.quad_comparison

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Quad-Layer Verification Engine</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Cross-verifies Physical Label, Barcode Database, E-Commerce Listing, and Purchase Receipt.
          </p>
        </div>
        <Select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="sm:w-80">
          {investigations.map((i) => (
            <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
          ))}
        </Select>
      </div>

      {err && <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{err}</div>}
      {msg && <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">{msg}</div>}

      {/* Matrix */}
      {quad && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <Layers className="h-5 w-5 text-sky-400" /> Four-Source Comparison Matrix
            </div>
            <div className="flex flex-wrap gap-2">
              {Object.entries(quad.sources || {}).map(([k, s]: [string, any]) => (
                <Badge key={k} tone={s.available ? (s.simulated ? 'warning' : 'success') : 'neutral'}>
                  {s.label}: {s.available ? (s.simulated ? 'Demo Data' : 'Available') : 'Unavailable'}
                </Badge>
              ))}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                <tr>
                  <th className="py-2.5 pr-4">Field</th>
                  <th className="py-2.5 pr-4">Physical Label</th>
                  <th className="py-2.5 pr-4">Barcode Database</th>
                  <th className="py-2.5 pr-4">Online Listing</th>
                  <th className="py-2.5 pr-4">Purchase Receipt</th>
                  <th className="py-2.5 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {(quad.matrix || []).map((row: any) => (
                  <tr key={row.field} className={row.status === 'mismatch' ? 'bg-rose-500/5' : ''}>
                    <td className="py-2.5 pr-4 font-semibold">{row.field}</td>
                    <td className="py-2.5 pr-4 font-mono-tech">{row.physical_label}</td>
                    <td className="py-2.5 pr-4 font-mono-tech">{row.barcode_db}</td>
                    <td className="py-2.5 pr-4 font-mono-tech">{row.ecommerce}</td>
                    <td className="py-2.5 pr-4 font-mono-tech">{row.receipt}</td>
                    <td className="py-2.5 text-right">
                      {row.status === 'mismatch' ? (
                        <Badge tone="danger">Discrepancy</Badge>
                      ) : (
                        <Badge tone="success">Aligned / Partial</Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {(quad.discrepancies || []).length > 0 ? (
            <div className="space-y-2">
              {quad.discrepancies.map((d: any, idx: number) => (
                <div key={idx} className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                  <div>
                    <div className="font-semibold text-rose-300">{d.title}</div>
                    <div className="text-[var(--text-secondary)]">{d.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs text-emerald-400">
              <CheckCircle2 className="h-4 w-4" /> No cross-source discrepancies detected across available sources.
            </div>
          )}

          <p className="text-[11px] text-[var(--text-secondary)]">{quad.note}</p>
        </Card>
      )}

      {/* Forms for Layer 3 & Layer 4 */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="space-y-4">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <Globe className="h-5 w-5 text-amber-400" /> Layer 3: Add E-Commerce Listing Evidence
          </div>
          <form onSubmit={submitListing} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Input placeholder="Platform (e.g. Marketplace)" value={platform} onChange={(e) => setPlatform(e.target.value)} />
              <Input placeholder="Listing URL (https://...)" value={listingUrl} onChange={(e) => setListingUrl(e.target.value)} />
            </div>
            <Input placeholder="Listed Product Title" value={productTitle} onChange={(e) => setProductTitle(e.target.value)} />
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Input type="number" step="0.01" placeholder="MRP ₹" value={listedMrp} onChange={(e) => setListedMrp(e.target.value)} />
              <Input type="number" step="0.01" placeholder="Selling ₹" value={listedSell} onChange={(e) => setListedSell(e.target.value)} />
              <Input placeholder="Qty (e.g. 250 g)" value={listedQty} onChange={(e) => setListedQty(e.target.value)} />
              <Input placeholder="Origin" value={listedOrigin} onChange={(e) => setListedOrigin(e.target.value)} />
            </div>
            <Button type="submit" size="sm">Save Listing Evidence</Button>
          </form>
        </Card>

        <Card className="space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display text-base font-bold">
              <Receipt className="h-5 w-5 text-emerald-400" /> Layer 4: Purchase Receipt Evidence
            </div>
            {invDetail?.receipt?.id && (
              <Button size="sm" variant="danger" onClick={() => deleteReceipt(invDetail.receipt.id)}>
                <Trash2 className="h-3.5 w-3.5" /> Delete Receipt
              </Button>
            )}
          </div>
          <form onSubmit={submitReceipt} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Input placeholder="Retailer Name" value={retailer} onChange={(e) => setRetailer(e.target.value)} />
              <Input placeholder="Product Line Item" value={recDesc} onChange={(e) => setRecDesc(e.target.value)} />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Input type="number" step="0.1" placeholder="Qty" value={recQty} onChange={(e) => setRecQty(e.target.value)} />
              <Input type="number" step="0.01" placeholder="Unit Price ₹" value={recUnitPrice} onChange={(e) => setRecUnitPrice(e.target.value)} />
              <Input type="number" step="0.01" placeholder="Total Paid ₹" value={recTotal} onChange={(e) => setRecTotal(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" size="sm">Save Receipt Entry</Button>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs hover:border-sky-400">
                <Upload className="h-3.5 w-3.5" /> Upload Receipt Photo (OCR + Redact PII)
                <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={uploadReceiptFile} />
              </label>
            </div>
          </form>
        </Card>
      </div>
    </div>
  )
}
