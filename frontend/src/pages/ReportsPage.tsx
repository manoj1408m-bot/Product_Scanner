import React, { useEffect, useState } from 'react'
import { CheckCircle2, Download, FileText, ShieldCheck } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { Badge, Button, Card, Input, Select } from '@/components/ui/primitives'

export const ReportsPage: React.FC = () => {
  const { user } = useAuth()
  const [reports, setReports] = useState<any[]>([])
  const [investigations, setInvestigations] = useState<any[]>([])
  const [selectedInv, setSelectedInv] = useState('')
  const [verifyToken, setVerifyToken] = useState('')
  const [verifyRes, setVerifyRes] = useState<any>(null)
  const [verifyErr, setVerifyErr] = useState('')

  const load = () => {
    api.get<any[]>('/api/reports').then(setReports).catch(() => {})
    api.get<any[]>('/api/investigations').then((list) => {
      setInvestigations(list)
      if (!selectedInv && list.length > 0) setSelectedInv(String(list[0].id))
    }).catch(() => {})
  }

  useEffect(() => {
    load()
  }, [])

  const handleGenerate = async () => {
    if (!selectedInv) return
    const rtype = user?.role === 'inspector' || user?.role === 'admin' ? 'inspector_reviewed' : 'preliminary_automated'
    await api.post('/api/reports/generate', { investigation_id: Number(selectedInv), report_type: rtype })
    load()
  }

  const handleDownload = async (r: any) => {
    const blob = await api.downloadBlob(r.download_url)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${r.report_code}.pdf`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault()
    setVerifyErr('')
    setVerifyRes(null)
    try {
      const res = await api.get<any>(`/api/reports/verify/${verifyToken.trim()}`)
      setVerifyRes(res)
    } catch (err: any) {
      setVerifyErr(err.message)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">Evidence-Based PDF Reports</h1>
        <p className="text-xs text-[var(--text-secondary)]">
          SHA-256 checksummed regulatory investigation reports distinguishing preliminary automated outputs from inspector-reviewed reports.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-6 space-y-3">
          <div className="font-display text-sm font-bold">Generate New Report</div>
          <div className="flex flex-wrap gap-2">
            <Select value={selectedInv} onChange={(e) => setSelectedInv(e.target.value)} className="flex-1">
              {investigations.map((i) => (
                <option key={i.id} value={i.id}>{i.investigation_code} — {i.title}</option>
              ))}
            </Select>
            <Button onClick={handleGenerate}>
              <FileText className="h-4 w-4" /> Generate PDF
            </Button>
          </div>
        </Card>

        <Card className="lg:col-span-6 space-y-3">
          <div className="font-display text-sm font-bold">Verify Report Authenticity Token (Non-PII)</div>
          <form onSubmit={handleVerify} className="flex gap-2">
            <Input
              value={verifyToken}
              onChange={(e) => setVerifyToken(e.target.value)}
              placeholder="Enter verification token..."
              className="font-mono-tech"
            />
            <Button type="submit" variant="secondary">
              <ShieldCheck className="h-4 w-4" /> Verify
            </Button>
          </form>
          {verifyErr && <div className="text-xs text-rose-400">{verifyErr}</div>}
          {verifyRes && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-400">
                <CheckCircle2 className="h-4 w-4" /> Verified: {verifyRes.report_code} ({verifyRes.report_type})
              </div>
              <div className="mt-1 font-mono-tech text-[11px] break-all">SHA-256: {verifyRes.sha256_checksum}</div>
              <div className="mt-0.5 text-[11px] text-[var(--text-secondary)]">{verifyRes.privacy_notice}</div>
            </div>
          )}
        </Card>
      </div>

      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
            <tr>
              <th className="py-2.5 pr-4">Report ID</th>
              <th className="py-2.5 pr-4">Investigation</th>
              <th className="py-2.5 pr-4">Classification</th>
              <th className="py-2.5 pr-4">SHA-256 Checksum</th>
              <th className="py-2.5 pr-4">Verify Token</th>
              <th className="py-2.5 text-right">Download</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-subtle)]">
            {reports.map((r) => (
              <tr key={r.id}>
                <td className="py-2.5 pr-4 font-mono-tech text-sky-400">{r.report_code}</td>
                <td className="py-2.5 pr-4">{r.investigation_title || r.investigation_code}</td>
                <td className="py-2.5 pr-4">
                  <Badge tone={r.report_type === 'inspector_reviewed' ? 'success' : 'warning'}>
                    {r.report_type === 'inspector_reviewed' ? 'Inspector Reviewed' : 'Preliminary Automated'}
                  </Badge>
                </td>
                <td className="py-2.5 pr-4 font-mono-tech text-[11px]">{r.sha256_checksum.slice(0, 18)}...</td>
                <td className="py-2.5 pr-4 font-mono-tech">{r.verification_token}</td>
                <td className="py-2.5 text-right">
                  <Button size="sm" variant="outline" onClick={() => handleDownload(r)}>
                    <Download className="h-3.5 w-3.5" /> PDF
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
