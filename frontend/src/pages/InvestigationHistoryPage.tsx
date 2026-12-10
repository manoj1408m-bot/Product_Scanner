import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { FileSearch, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, EmptyState, Input, StatusBadge } from '@/components/ui/primitives'

export const InvestigationHistoryPage: React.FC = () => {
  const [items, setItems] = useState<any[]>([])
  const [search, setSearch] = useState('')
  const [includeDemo, setIncludeDemo] = useState(true)

  useEffect(() => {
    api.get<any[]>(`/api/investigations?include_demo=${includeDemo}`).then(setItems).catch(() => {})
  }, [includeDemo])

  const filtered = items.filter((i) => {
    const q = search.toLowerCase()
    return !q || i.title.toLowerCase().includes(q) || (i.barcode || '').includes(q) || i.investigation_code.toLowerCase().includes(q)
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">Investigation History</h1>
          <p className="text-xs text-[var(--text-secondary)]">Browse completed and in-progress compliance investigations.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--text-secondary)]" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search title, barcode, ID..." className="pl-9 w-64" />
          </div>
          <Button variant="outline" size="sm" onClick={() => setIncludeDemo((v) => !v)}>
            {includeDemo ? 'Showing Real + Demo' : 'Real Only'}
          </Button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={<FileSearch className="h-6 w-6" />}
          title="No Matching Investigations"
          description="Start a new product investigation or enable demonstration scenarios."
          action={<Link to="/app/investigate"><Button size="sm">Start Investigation</Button></Link>}
        />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
              <tr>
                <th className="py-2.5 pr-4">Code</th>
                <th className="py-2.5 pr-4">Product / Title</th>
                <th className="py-2.5 pr-4">Barcode</th>
                <th className="py-2.5 pr-4">Stage</th>
                <th className="py-2.5 pr-4">Coverage</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {filtered.map((inv) => (
                <tr key={inv.id} className="hover:bg-slate-800/20">
                  <td className="py-2.5 pr-4 font-mono-tech text-sky-400">{inv.investigation_code}</td>
                  <td className="py-2.5 pr-4 font-medium">
                    {inv.title}
                    {inv.is_demo && <Badge tone="warning" className="ml-2">DEMO</Badge>}
                  </td>
                  <td className="py-2.5 pr-4 font-mono-tech">{inv.barcode || '—'}</td>
                  <td className="py-2.5 pr-4 font-mono-tech">{inv.agent_stage}</td>
                  <td className="py-2.5 pr-4 font-mono-tech">{inv.declaration_coverage}%</td>
                  <td className="py-2.5 pr-4"><StatusBadge status={inv.overall_status} /></td>
                  <td className="py-2.5 text-right">
                    <Link to={`/app/investigate?id=${inv.id}`} className="text-sky-400 hover:underline">Open</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
