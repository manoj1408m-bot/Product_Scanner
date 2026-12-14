import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ShieldAlert, Sparkles, UserCheck } from 'lucide-react'
import { Button, Card, Input, Select, Badge } from '@/components/ui/primitives'
import { useAuth } from '@/context/AuthContext'

const DEMO_ACCOUNTS = [
  { email: 'consumer.demo@niyam360.in', role: 'Consumer Mode', desc: 'Scan products, upload receipts, check overcharging & complaints.' },
  { email: 'inspector.demo@niyam360.in', role: 'Inspector Mode', desc: 'Full evidence review, confirm violations, batch intelligence & official PDFs.' },
  { email: 'manufacturer.demo@niyam360.in', role: 'Manufacturer Mode', desc: 'Pre-print validation & Compliance Repair Studio.' },
]

export const AuthPage: React.FC = () => {
  const [searchParams] = useSearchParams()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [role, setRole] = useState('consumer')
  const [organization, setOrganization] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [autofillGuard, setAutofillGuard] = useState(true)

  useEffect(() => {
    const timer = window.setTimeout(() => setAutofillGuard(false), 400)
    return () => window.clearTimeout(timer)
  }, [mode])

  const { login, register, loginDemo } = useAuth()
  const navigate = useNavigate()
  const highlightDemo = searchParams.get('demo') === 'true'

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      if (mode === 'login') {
        await login(email, password)
      } else {
        await register({ email, full_name: fullName, password, role, organization })
      }
      navigate('/app')
    } catch (err: any) {
      setError(err.message || 'Authentication failed.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDemoLogin = async (demoEmail: string) => {
    setError('')
    setSubmitting(true)
    try {
      await loginDemo(demoEmail)
      navigate(highlightDemo ? '/app/investigate?demo=true' : '/app')
    } catch (err: any) {
      setError(err.message || 'Demo login failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-[var(--bg-primary)] px-4 py-10 text-[var(--text-primary)]">
      <div className="mx-auto max-w-5xl">
        <Link to="/" className="mb-6 inline-flex items-center gap-2 text-sm text-[var(--text-secondary)] hover:text-[var(--text-primary)]">
          <ArrowLeft className="h-4 w-4" /> Back to NIYAM 360 Home
        </Link>

        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Standard Auth */}
          <Card className="lg:col-span-6 space-y-5">
            <div>
              <span className="font-mono-tech text-xs text-sky-400">ROLE-BASED ACCESS CONTROL</span>
              <h1 className="mt-1 font-display text-2xl font-bold">
                {mode === 'login' ? 'Sign In to NIYAM 360' : 'Create an Investigation Account'}
              </h1>
            </div>

            <div className="flex rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-1">
              <button
                type="button"
                onClick={() => { setMode('login'); setEmail(''); setPassword(''); setAutofillGuard(true) }}
                className={`flex-1 rounded-md py-1.5 text-sm font-medium cursor-pointer ${mode === 'login' ? 'bg-sky-500 text-slate-950' : 'text-[var(--text-secondary)]'}`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => { setMode('register'); setEmail(''); setPassword(''); setAutofillGuard(true) }}
                className={`flex-1 rounded-md py-1.5 text-sm font-medium cursor-pointer ${mode === 'register' ? 'bg-sky-500 text-slate-950' : 'text-[var(--text-secondary)]'}`}
              >
                Register
              </button>
            </div>

            {error && (
              <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
                <ShieldAlert className="h-4 w-4 shrink-0" /> {error}
              </div>
            )}

            <form onSubmit={handleSubmit} autoComplete="off" className="space-y-4">
              {mode === 'register' && (
                <>
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">Full Name</label>
                    <Input
                      name="niyam_register_full_name"
                      autoComplete="off"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                      placeholder="e.g. Ananya Rao"
                    />
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs text-[var(--text-secondary)]">Account Mode</label>
                      <Select value={role} onChange={(e) => setRole(e.target.value)}>
                        <option value="consumer">Consumer Mode</option>
                        <option value="manufacturer">Manufacturer Mode</option>
                      </Select>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs text-[var(--text-secondary)]">Organization (Optional)</label>
                      <Input
                        name="niyam_register_org"
                        autoComplete="off"
                        value={organization}
                        onChange={(e) => setOrganization(e.target.value)}
                        placeholder="Company or Consumer"
                      />
                    </div>
                  </div>
                </>
              )}
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Email Address</label>
                <Input
                  type="email"
                  name="niyam_auth_email"
                  autoComplete="off"
                  readOnly={autofillGuard}
                  onFocus={() => setAutofillGuard(false)}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  placeholder="Enter your email"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--text-secondary)]">Password</label>
                <Input
                  type="password"
                  name="niyam_auth_password"
                  autoComplete="new-password"
                  readOnly={autofillGuard}
                  onFocus={() => setAutofillGuard(false)}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  placeholder="Enter your password"
                />
              </div>
              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? 'Authenticating...' : mode === 'login' ? 'Sign In' : 'Create Account'}
              </Button>
            </form>
          </Card>

          {/* Clearly Labeled Demo Accounts */}
          <Card className={`lg:col-span-6 space-y-4 ${highlightDemo ? 'ring-2 ring-sky-400/60' : ''}`}>
            <div className="flex items-center justify-between">
              <Badge tone="warning"><Sparkles className="h-3 w-3" /> Hackathon Demonstration Mode</Badge>
              <span className="font-mono-tech text-[11px] text-[var(--text-secondary)]">Password: Demo@1234</span>
            </div>
            <h2 className="font-display text-xl font-bold">One-Click Role Demo Accounts</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Demo accounts operate in an isolated demonstration scope with synthetic product scenarios and cannot alter production/admin records.
            </p>
            <div className="space-y-2.5">
              {DEMO_ACCOUNTS.map((acc) => (
                <div
                  key={acc.email}
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3"
                >
                  <div>
                    <div className="flex items-center gap-2 text-sm font-semibold">
                      <UserCheck className="h-4 w-4 text-sky-400" /> {acc.role}
                    </div>
                    <div className="mt-0.5 text-xs text-[var(--text-secondary)]">{acc.desc}</div>
                    <div className="mt-1 font-mono-tech text-[11px] text-sky-400">{acc.email}</div>
                  </div>
                  <Button size="sm" variant="secondary" disabled={submitting} onClick={() => handleDemoLogin(acc.email)}>
                    Enter Demo
                  </Button>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
