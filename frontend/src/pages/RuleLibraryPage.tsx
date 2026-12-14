import React, { useEffect, useState } from 'react'
import { BookOpen, ExternalLink, FileCheck2, HelpCircle, Search, ShieldCheck } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Card, Input, Select } from '@/components/ui/primitives'

export const RuleLibraryPage: React.FC = () => {
  const [rules, setRules] = useState<any[]>([])
  const [sources, setSources] = useState<any[]>([])
  const [keyword, setKeyword] = useState('')
  const [category, setCategory] = useState('ALL')
  const [selectedRule, setSelectedRule] = useState<any>(null)

  useEffect(() => {
    const params = new URLSearchParams()
    if (keyword.trim()) params.set('keyword', keyword.trim())
    if (category !== 'ALL') params.set('category', category)
    api.get<any[]>(`/api/rules?${params.toString()}`).then((list) => {
      setRules(list)
      if (list.length > 0 && (!selectedRule || !list.some((x) => x.id === selectedRule.id))) {
        setSelectedRule(list[0])
      }
    }).catch(() => {})
  }, [keyword, category])

  useEffect(() => {
    api.get<any[]>('/api/regulations/sources').then(setSources).catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
          <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Legal Rule Library</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Version-controlled Government of India rules backed by official Gazette references &amp; SHA-256 digests. Draft entries are excluded from enforcement.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--text-secondary)]" />
            <Input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="Search rule, clause, authority..." className="pl-9 w-60" />
          </div>
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-48">
            <option value="ALL">All Categories</option>
            <option value="Packaged foods">Packaged foods</option>
            <option value="Beverages">Beverages</option>
            <option value="Cosmetics">Cosmetics</option>
            <option value="Personal care">Personal care</option>
            <option value="Household products">Household products</option>
            <option value="Electronic accessories">Electronic accessories</option>
            <option value="Medicines">Medicines</option>
          </Select>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7 overflow-hidden p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-[var(--text-secondary)]">
                <tr>
                  <th className="px-3 py-2.5">Rule</th>
                  <th className="px-3 py-2.5">Authority &amp; Clause</th>
                  <th className="px-3 py-2.5">Effective</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {rules.map((r) => (
                  <tr
                    key={r.id}
                    className={selectedRule?.id === r.id ? 'bg-sky-500/10' : 'hover:bg-slate-800/30'}
                  >
                    <td className="px-3 py-2.5">
                      <div className="font-mono-tech text-[11px] text-sky-400">{r.rule_code}</div>
                      <div className="font-medium text-[var(--text-primary)]">{r.title}</div>
                    </td>
                    <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                      <div>{r.government_authority}</div>
                      <div className="text-[11px]">{r.clause_reference}</div>
                    </td>
                    <td className="px-3 py-2.5 font-mono-tech text-[11px] text-[var(--text-secondary)]">
                      {r.effective_date || 'N/A'}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge tone={r.human_review_status === 'quarantined' ? 'danger' : r.verification_status === 'verified' ? 'success' : 'warning'}>
                        {r.human_review_status === 'quarantined' ? 'QUARANTINED' : r.verification_status.toUpperCase()}
                      </Badge>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => setSelectedRule(r)}
                        className="text-sky-400 hover:underline font-medium cursor-pointer"
                      >
                        View Regulation
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="lg:col-span-5 space-y-4 h-fit sticky top-20">
          {selectedRule ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono-tech text-xs text-sky-400">{selectedRule.rule_code}</span>
                <div className="flex items-center gap-1.5">
                  <Badge tone={selectedRule.human_review_status === 'quarantined' ? 'danger' : selectedRule.verification_status === 'verified' ? 'success' : 'warning'}>
                    {selectedRule.human_review_status === 'quarantined' ? 'Quarantined' : selectedRule.verification_status}
                  </Badge>
                  <Badge tone="neutral">{selectedRule.human_review_status}</Badge>
                </div>
              </div>
              <h2 className="font-display text-lg font-bold">{selectedRule.title}</h2>
              <div className="text-xs text-sky-300 font-medium">
                {selectedRule.government_authority} — {selectedRule.clause_reference}
              </div>
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{selectedRule.description}</p>

              <div className="grid grid-cols-2 gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-[11px]">
                <div>
                  <span className="text-[var(--text-secondary)]">Published: </span>
                  <strong className="font-mono-tech">{selectedRule.publication_date || 'N/A'}</strong>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Effective: </span>
                  <strong className="font-mono-tech">{selectedRule.effective_date || 'N/A'}</strong>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Superseded: </span>
                  <strong className="font-mono-tech">{selectedRule.superseded_date || 'Active'}</strong>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Verified: </span>
                  <strong className="font-mono-tech">{selectedRule.last_verification_date || 'N/A'}</strong>
                </div>
                {selectedRule.official_document_ref && (
                  <div className="col-span-2">
                    <span className="text-[var(--text-secondary)]">Official Ref: </span>
                    <strong className="font-mono-tech text-indigo-300">{selectedRule.official_document_ref}</strong>
                  </div>
                )}
                {selectedRule.source_document_hash && (
                  <div className="col-span-2 truncate">
                    <span className="text-[var(--text-secondary)]">Doc SHA-256: </span>
                    <span className="font-mono-tech text-emerald-300">{String(selectedRule.source_document_hash).slice(0, 24)}...</span>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-3.5 text-xs space-y-1">
                <div className="flex items-center gap-1.5 font-semibold text-indigo-300">
                  <HelpCircle className="h-4 w-4" /> Plain-Language Legal Explanation
                </div>
                <p>{selectedRule.plain_explanation}</p>
              </div>

              {selectedRule.required_evidence?.length > 0 && (
                <div className="text-xs space-y-1">
                  <div className="font-semibold flex items-center gap-1">
                    <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" /> Required Packaging Evidence:
                  </div>
                  <ul className="list-disc pl-4 text-[var(--text-secondary)]">
                    {selectedRule.required_evidence.map((ev: string, i: number) => (
                      <li key={i}>{ev}</li>
                    ))}
                  </ul>
                </div>
              )}

              {selectedRule.exemptions?.length > 0 && (
                <div className="text-xs space-y-1">
                  <div className="font-semibold">Statutory Exemptions:</div>
                  <ul className="list-disc pl-4 text-[var(--text-secondary)]">
                    {selectedRule.exemptions.map((ex: string, i: number) => (
                      <li key={i}>{ex}</li>
                    ))}
                  </ul>
                </div>
              )}

              {selectedRule.amendment_history?.length > 0 && (
                <div className="text-xs space-y-1">
                  <div className="font-semibold">Amendment History:</div>
                  <div className="space-y-1">
                    {selectedRule.amendment_history.map((am: any, idx: number) => (
                      <div key={idx} className="rounded bg-[var(--bg-secondary)] px-2.5 py-1.5 text-[11px]">
                        <span className="font-mono-tech text-sky-400">{am.ref} ({am.date})</span>: {am.summary}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <a
                href={selectedRule.official_source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 text-xs text-sky-400 hover:underline"
              >
                <BookOpen className="h-3.5 w-3.5" /> Official Government Source Reference <ExternalLink className="h-3 w-3" />
              </a>
            </>
          ) : (
            <div className="text-xs text-[var(--text-secondary)]">Select a rule to inspect full provenance, exemptions, and version history.</div>
          )}
        </Card>
      </div>

      {/* Official Government Source Document Integrity Table */}
      {sources.length > 0 && (
        <Card className="space-y-3">
          <div className="flex items-center gap-2 font-display text-base font-bold">
            <FileCheck2 className="h-5 w-5 text-emerald-400" /> Official Government Source Documents & Integrity Hashes
          </div>
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            {sources.map((s) => (
              <div key={s.doc_code} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-tech text-sky-400">{s.doc_code}</span>
                  <Badge tone="info">{s.check_status}</Badge>
                </div>
                <div className="font-semibold">{s.title}</div>
                <div className="text-[11px] text-[var(--text-secondary)]">{s.government_authority} • {s.official_document_ref}</div>
                <div className="font-mono-tech text-[10px] text-emerald-300 truncate">SHA-256: {s.sha256_hash}</div>
                <a href={s.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[11px] text-sky-400 hover:underline">
                  Official Portal <ExternalLink className="h-3 w-3" />
                </a>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
