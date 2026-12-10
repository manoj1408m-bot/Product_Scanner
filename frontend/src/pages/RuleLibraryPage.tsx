import React, { useEffect, useState } from 'react'
import { BookOpen, ExternalLink, HelpCircle, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Card, Input, Select } from '@/components/ui/primitives'

export const RuleLibraryPage: React.FC = () => {
  const [rules, setRules] = useState<any[]>([])
  const [keyword, setKeyword] = useState('')
  const [category, setCategory] = useState('ALL')
  const [selectedRule, setSelectedRule] = useState<any>(null)

  useEffect(() => {
    const params = new URLSearchParams()
    if (keyword.trim()) params.set('keyword', keyword.trim())
    if (category !== 'ALL') params.set('category', category)
    api.get<any[]>(`/api/rules?${params.toString()}`).then((list) => {
      setRules(list)
      if (!selectedRule && list.length > 0) setSelectedRule(list[0])
    }).catch(() => {})
  }, [keyword, category])

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Verified Legal Rule Library</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Searchable Legal Metrology (Packaged Commodities) Rules, 2011 and sector regulations. Unverified rules are excluded from compliance verdicts.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--text-secondary)]" />
            <Input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="Search rule or keyword..." className="pl-9 w-56" />
          </div>
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-44">
            <option value="ALL">All Categories</option>
            <option value="Packaged foods">Packaged foods</option>
            <option value="Beverages">Beverages</option>
            <option value="Cosmetics">Cosmetics</option>
            <option value="Medicines">Medicines</option>
            <option value="Imported commodities">Imported commodities</option>
          </Select>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 space-y-3">
          {rules.map((r) => (
            <button
              key={r.id}
              type="button"
              onClick={() => setSelectedRule(r)}
              className={`w-full text-left rounded-xl border p-4 transition cursor-pointer ${
                selectedRule?.id === r.id
                  ? 'border-sky-400 bg-sky-500/10'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-card)] hover:border-sky-500/40'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono-tech text-xs text-sky-400">{r.rule_code} • {r.clause_reference}</span>
                <Badge tone={r.verification_status === 'verified' ? 'success' : 'warning'}>
                  {r.verification_status.toUpperCase()}
                </Badge>
              </div>
              <div className="mt-1 font-display text-base font-bold">{r.title}</div>
              <div className="mt-1 text-xs text-[var(--text-secondary)]">{r.regulation_name}</div>
            </button>
          ))}
        </div>

        <Card className="lg:col-span-5 space-y-4 h-fit sticky top-20">
          {selectedRule ? (
            <>
              <div className="flex items-center justify-between">
                <span className="font-mono-tech text-xs text-sky-400">{selectedRule.rule_code}</span>
                <Badge tone={selectedRule.verification_status === 'verified' ? 'success' : 'warning'}>
                  {selectedRule.verification_status}
                </Badge>
              </div>
              <h2 className="font-display text-lg font-bold">{selectedRule.title}</h2>
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{selectedRule.description}</p>

              <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-3.5 text-xs space-y-1">
                <div className="flex items-center gap-1.5 font-semibold text-indigo-300">
                  <HelpCircle className="h-4 w-4" /> Plain-Language Legal Explanation Assistant
                </div>
                <p>{selectedRule.plain_explanation}</p>
              </div>

              {selectedRule.exemptions?.length > 0 && (
                <div className="text-xs space-y-1">
                  <div className="font-semibold">Exemptions:</div>
                  <ul className="list-disc pl-4 text-[var(--text-secondary)]">
                    {selectedRule.exemptions.map((ex: string, i: number) => (
                      <li key={i}>{ex}</li>
                    ))}
                  </ul>
                </div>
              )}

              <a
                href={selectedRule.official_source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 text-xs text-sky-400 hover:underline"
              >
                <BookOpen className="h-3.5 w-3.5" /> Official Source Reference <ExternalLink className="h-3 w-3" />
              </a>
            </>
          ) : (
            <div className="text-xs text-[var(--text-secondary)]">Select a rule to inspect details and exemptions.</div>
          )}
        </Card>
      </div>
    </div>
  )
}
