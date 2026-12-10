import React, { Suspense, lazy, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  ArrowRight,
  Bot,
  Box,
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  FileCheck2,
  Fingerprint,
  FlaskConical,
  Globe2,
  History,
  Layers,
  Menu,
  Moon,
  Scale,
  ScanBarcode,
  Shield,
  Sparkles,
  Sun,
  TrendingUp,
  Wrench,
  X,
} from 'lucide-react'
import { Button, Card, Badge } from '@/components/ui/primitives'
import { useTheme } from '@/context/ThemeContext'

const Hero3DPackage = lazy(() =>
  import('@/components/three/Hero3DPackage').then((m) => ({ default: m.Hero3DPackage })),
)

const FOUR_LAYERS = [
  {
    id: 'physical',
    title: 'Layer 1: Physical Product Packaging',
    subtitle: 'OpenCV Preprocessing + PaddleOCR Extraction',
    color: 'border-sky-500/40 bg-sky-500/10 text-sky-400',
    details: 'Extracts MRP, Net Quantity, Manufacturing/Expiry Dates, Batch No., Consumer Care, and Ingredients directly from captured multi-side package images with bounding boxes and OCR confidence.',
  },
  {
    id: 'barcode',
    title: 'Layer 2: Barcode Database Lookup',
    subtitle: 'Open Food Facts, Open Beauty Facts & GS1 Formats',
    color: 'border-indigo-500/40 bg-indigo-500/10 text-indigo-400',
    details: 'Validates EAN-13/EAN-8/UPC-A check digits and retrieves registered product metadata when available, gracefully handling offline or unknown barcodes.',
  },
  {
    id: 'ecommerce',
    title: 'Layer 3: E-Commerce Listing Evidence',
    subtitle: 'SSRF-Protected Listing & Manual Upload',
    color: 'border-amber-500/40 bg-amber-500/10 text-amber-400',
    details: 'Cross-checks listed MRP, net quantity, manufacturer, and Country of Origin declared on online marketplaces against physical packaging.',
  },
  {
    id: 'receipt',
    title: 'Layer 4: Purchase Receipt Verification',
    subtitle: 'Receipt OCR + Automatic PII Redaction',
    color: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-400',
    details: 'Extracts retailer, unit selling price, quantity, tax, and total paid while redacting sensitive card/UPI/phone numbers to detect potential MRP overcharging.',
  },
]

const INNOVATIONS = [
  { icon: Bot, title: 'Autonomous Inspection Agent', desc: 'Actively requests missing rear/side package views and receipt evidence instead of stopping after a single scan.' },
  { icon: Box, title: '3D Product Digital Twin', desc: 'Maps multi-angle label captures onto an interactive 3D package with color-coded legal evidence pins.' },
  { icon: Layers, title: 'Quad-Layer Verification', desc: 'Cross-verifies physical label, barcode database, e-commerce listing, and purchase receipt in one matrix.' },
  { icon: Fingerprint, title: 'Batch Evolution Intelligence', desc: 'Tracks perceptual hashes and batch timelines to detect MRP jumps, shrinking net quantities, or dropped declarations.' },
  { icon: Eye, title: 'AI Label Forensics', desc: 'OpenCV Error Level Analysis, sticker boundary detection, glare flags, and alignment irregularity indicators.' },
  { icon: Wrench, title: 'Compliance Repair Studio', desc: 'Interactive label editor for manufacturers to fix missing declarations and watch compliance coverage update live.' },
  { icon: Scale, title: 'Physical Quantity Verification', desc: 'Compares measured net weight against declared quantity using verified Legal Metrology First Schedule MPE tolerances.' },
  { icon: History, title: 'Regulatory Time Machine', desc: 'Re-evaluate packaging against historical, currently effective, or amended Legal Metrology rule versions.' },
  { icon: TrendingUp, title: 'Predictive Intelligence', desc: 'Explainable category and batch risk triage highlighting where targeted inspections add maximum value.' },
  { icon: FlaskConical, title: 'Stress Testing Laboratory', desc: 'Injects controlled blur, glare, rotation, and missing-MRP mutations to measure real OCR precision, recall, and CER.' },
]

export const LandingPage: React.FC = () => {
  const { theme, reducedMotion, toggleTheme } = useTheme()
  const [activeLayer, setActiveLayer] = useState(FOUR_LAYERS[0])
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  return (
    <div className="min-h-screen bg-[var(--bg-primary)] text-[var(--text-primary)]">
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-[var(--border-subtle)] bg-[var(--bg-primary)]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-sky-400 to-indigo-500 font-display text-sm font-bold text-slate-950">
              N360
            </div>
            <div>
              <span className="font-display text-lg font-bold tracking-tight">NIYAM 360</span>
              <span className="ml-2 hidden rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono-tech text-[10px] text-sky-400 sm:inline-block">
                SIH26034
              </span>
            </div>
          </div>

          <nav className="hidden items-center gap-6 text-sm text-[var(--text-secondary)] md:flex">
            <a href="#problem" className="hover:text-[var(--text-primary)]">Problem</a>
            <a href="#four-layer" className="hover:text-[var(--text-primary)]">Quad-Layer</a>
            <a href="#innovations" className="hover:text-[var(--text-primary)]">Innovations</a>
            <a href="#sdg" className="hover:text-[var(--text-primary)]">SDG Impact</a>
          </nav>

          <div className="hidden items-center gap-3 md:flex">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="rounded-lg border border-[var(--border-subtle)] p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <Link to="/auth">
              <Button variant="outline" size="sm">Sign In</Button>
            </Link>
            <Link to="/auth?demo=true">
              <Button size="sm">View Live Demo</Button>
            </Link>
          </div>

          <button
            type="button"
            className="md:hidden rounded-lg border border-[var(--border-subtle)] p-2"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label="Toggle Menu"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="border-t border-[var(--border-subtle)] bg-[var(--bg-secondary)] px-4 py-4 md:hidden space-y-3">
            <div className="flex flex-col gap-2 text-sm">
              <a href="#problem" onClick={() => setMobileMenuOpen(false)}>Problem Overview</a>
              <a href="#four-layer" onClick={() => setMobileMenuOpen(false)}>Quad-Layer Engine</a>
              <a href="#innovations" onClick={() => setMobileMenuOpen(false)}>Innovations</a>
              <a href="#sdg" onClick={() => setMobileMenuOpen(false)}>SDG Mapping</a>
            </div>
            <div className="flex gap-2 pt-2">
              <Link to="/auth" className="flex-1"><Button variant="outline" className="w-full" size="sm">Sign In</Button></Link>
              <Link to="/auth?demo=true" className="flex-1"><Button className="w-full" size="sm">Live Demo</Button></Link>
            </div>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden border-b border-[var(--border-subtle)] py-14 sm:py-20">
        <div className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-10 px-4 sm:px-6 lg:grid-cols-12">
          <motion.div
            initial={reducedMotion ? false : { opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="lg:col-span-7 space-y-6"
          >
            <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/30 bg-sky-500/10 px-3.5 py-1 text-xs font-medium text-sky-400">
              <Sparkles className="h-3.5 w-3.5" />
              Scan. Investigate. Verify. Prevent.
            </div>
            <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl lg:text-[3.25rem] leading-[1.12]">
              NIYAM 360
              <span className="mt-2 block bg-gradient-to-r from-sky-400 to-indigo-400 bg-clip-text text-transparent">
                The Future of Intelligent Product Compliance.
              </span>
            </h1>
            <p className="max-w-2xl text-base leading-relaxed text-[var(--text-secondary)] sm:text-lg">
              An autonomous AI-powered inspection platform that investigates packaged commodities,
              cross-verifies product information and detects potential regulatory violations through
              intelligent evidence analysis.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <Link to="/auth">
                <Button size="lg">
                  Start Investigation <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <a href="#innovations">
                <Button variant="outline" size="lg">Explore Platform</Button>
              </a>
              <Link to="/auth?demo=true">
                <Button variant="secondary" size="lg">View Live Demo</Button>
              </Link>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              Built for Legal Metrology (Packaged Commodities) Rules, 2011 • Deterministic Rule Engine • No fabricated inspection statistics
            </p>
          </motion.div>

          <div className="lg:col-span-5">
            <Suspense
              fallback={
                <div className="flex h-[400px] items-center justify-center rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-sm text-[var(--text-secondary)]">
                  Loading Interactive 3D Package Twin...
                </div>
              }
            >
              <Hero3DPackage reducedMotion={reducedMotion} />
            </Suspense>
          </div>
        </div>
      </section>

      {/* Problem Overview & How it Works */}
      <section id="problem" className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
          <Card className="space-y-4">
            <Badge tone="warning">Problem Statement • SIH26034</Badge>
            <h2 className="font-display text-2xl font-bold">Why Conventional OCR Scanners Fall Short</h2>
            <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
              Basic barcode or OCR apps scan a single front photo and fail when mandatory declarations (MRP, manufacturer address, consumer care, country of origin) sit on rear or side panels, or when blurred glare hides text. Worse, they cannot detect MRP overcharging on purchase receipts or discrepancies on e-commerce listings.
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 pt-2">
              <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-3 text-xs">
                <span className="font-semibold text-rose-400 block mb-1">Never Guessing Violations</span>
                Unreadable or blurred text is flagged for recapture—never misclassified as a legal violation.
              </div>
              <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-3 text-xs">
                <span className="font-semibold text-emerald-400 block mb-1">Deterministic Legal Rules</span>
                Version-controlled rules from Legal Metrology Rules, 2011 evaluate verified clauses, not LLM guesses.
              </div>
            </div>
          </Card>

          <Card className="space-y-4">
            <Badge tone="info">Autonomous Investigation Workflow</Badge>
            <h2 className="font-display text-2xl font-bold">How NIYAM 360 Investigates</h2>
            <div className="space-y-3 text-sm">
              {[
                ['1. Observe & Quality Gate', 'Scans barcode (EAN/UPC/QR) and checks blur, brightness, glare & resolution before OCR.'],
                ['2. Autonomous Evidence Requests', 'Detects missing mandatory fields and guides the user to capture rear/side panels or receipts.'],
                ['3. Quad-Layer Cross-Verification', 'Normalizes and compares physical packaging, barcode DB, online listing, and purchase receipt.'],
                ['4. Repair, Review & SHA-256 Report', 'Manufacturers fix missing declarations in the Repair Studio; inspectors confirm findings and export signed PDFs.'],
              ].map(([t, d]) => (
                <div key={t} className="flex gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
                  <div>
                    <div className="font-semibold">{t}</div>
                    <div className="text-xs text-[var(--text-secondary)]">{d}</div>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </section>

      {/* Interactive Four-Layer Verification Diagram */}
      <section id="four-layer" className="border-y border-[var(--border-subtle)] bg-[var(--bg-secondary)]/60 py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <Badge tone="info">Flagship Architecture</Badge>
            <h2 className="mt-2 font-display text-3xl font-bold">Interactive Quad-Layer Verification Engine</h2>
            <p className="mt-2 text-sm text-[var(--text-secondary)]">
              Click any evidence layer below to inspect how NIYAM 360 cross-verifies independent sources while ensuring external discrepancies alone are never treated as confirmed violations.
            </p>
          </div>
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:col-span-7">
              {FOUR_LAYERS.map((layer) => (
                <button
                  key={layer.id}
                  type="button"
                  onClick={() => setActiveLayer(layer)}
                  className={`text-left rounded-xl border p-4 transition cursor-pointer ${
                    activeLayer.id === layer.id
                      ? `${layer.color} ring-2 ring-sky-400/50`
                      : 'border-[var(--border-subtle)] bg-[var(--bg-card)] hover:border-sky-500/40'
                  }`}
                >
                  <div className="font-display text-sm font-bold">{layer.title}</div>
                  <div className="mt-1 font-mono-tech text-xs opacity-80">{layer.subtitle}</div>
                </button>
              ))}
            </div>
            <Card className="lg:col-span-5 flex flex-col justify-between space-y-4">
              <div>
                <span className="font-mono-tech text-xs text-sky-400">ACTIVE LAYER SPECIFICATION</span>
                <h3 className="mt-1 font-display text-xl font-bold">{activeLayer.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-secondary)]">{activeLayer.details}</p>
              </div>
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs font-mono-tech text-[var(--text-secondary)]">
                Output: Normalized units (g/ml/INR) → Comparison Matrix → Potential Discrepancy Flags
              </div>
            </Card>
          </div>
        </div>
      </section>

      {/* 10 Innovations */}
      <section id="innovations" className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
        <div className="mb-10 max-w-2xl">
          <Badge tone="info">10 Core Innovations</Badge>
          <h2 className="mt-2 font-display text-3xl font-bold">Built as an Investigation Ecosystem</h2>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {INNOVATIONS.map((item) => (
            <Card key={item.title} className="flex flex-col gap-3 hover:border-sky-500/40 transition">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-500/10 text-sky-400">
                <item.icon className="h-5 w-5" />
              </div>
              <h3 className="font-display text-sm font-bold">{item.title}</h3>
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{item.desc}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* Technology Architecture + Roles */}
      <section className="border-y border-[var(--border-subtle)] bg-[var(--bg-secondary)]/50 py-16">
        <div className="mx-auto grid max-w-7xl grid-cols-1 gap-6 px-4 sm:px-6 lg:grid-cols-3">
          <Card className="space-y-3">
            <div className="flex items-center gap-2 text-sky-400 font-display font-bold">
              <Cpu className="h-5 w-5" /> AI & Computer Vision Stack
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              OpenCV quality gating (Laplacian blur, glare, CLAHE contrast, Error Level Analysis), PaddleOCR (RapidOCR ONNX), hybrid text/metadata product classification, and deterministic legal evaluation.
            </p>
          </Card>
          <Card className="space-y-3">
            <div className="flex items-center gap-2 text-indigo-400 font-display font-bold">
              <Shield className="h-5 w-5" /> Consumer & Inspector Protection
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              Consumers verify declarations, ingredients, and receipt overcharging with PII redaction. Inspectors review evidence, examine batch evolution, and issue SHA-256 verified PDF reports.
            </p>
          </Card>
          <Card className="space-y-3">
            <div className="flex items-center gap-2 text-emerald-400 font-display font-bold">
              <Database className="h-5 w-5" /> Manufacturer Pre-Print Validation
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              Manufacturers validate draft labels in the Compliance Repair Studio before printing, testing declarations against current and upcoming verified rule versions.
            </p>
          </Card>
        </div>
      </section>

      {/* SDG Mapping */}
      <section id="sdg" className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
        <div className="mb-8 max-w-2xl">
          <Badge tone="success">Sustainable Development Alignment</Badge>
          <h2 className="mt-2 font-display text-3xl font-bold">UN SDG Goal Mapping</h2>
          <p className="mt-2 text-xs text-[var(--text-secondary)]">
            Conceptual alignment only; NIYAM 360 does not claim official United Nations or government endorsement.
          </p>
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <Card className="space-y-2 border-amber-500/30">
            <div className="font-mono-tech text-xs text-amber-400">PRIMARY • SDG 12</div>
            <h3 className="font-display text-lg font-bold">Responsible Consumption & Production</h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Promotes transparent product declarations, honest unit-price labelling, and informed consumer decisions.
            </p>
          </Card>
          <Card className="space-y-2 border-sky-500/30">
            <div className="font-mono-tech text-xs text-sky-400">PRIMARY • SDG 16</div>
            <h3 className="font-display text-lg font-bold">Peace, Justice & Strong Institutions</h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Supports evidence-based regulatory inspection, versioned legal transparency, and audit-logged enforcement.
            </p>
          </Card>
          <Card className="space-y-2 border-indigo-500/30">
            <div className="font-mono-tech text-xs text-indigo-400">PRIMARY • SDG 9</div>
            <h3 className="font-display text-lg font-bold">Industry, Innovation & Infrastructure</h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Advances regulatory technology infrastructure using computer vision, 3D twins, and automated pre-print repair.
            </p>
          </Card>
        </div>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 text-xs">
            <span className="font-semibold text-emerald-400">Indirect / Conditional • SDG 3 (Good Health & Well-being):</span> Clearer allergen, ingredient, and expiry visibility helps consumers avoid expired or mislabelled consumables.
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-4 text-xs">
            <span className="font-semibold text-sky-400">Indirect / Conditional • SDG 8 (Decent Work & Economic Growth):</span> Fair market pricing and pre-production compliance checks reduce recall penalties for MSMEs.
          </div>
        </div>
      </section>

      {/* CTA */}
      <section className="border-t border-[var(--border-subtle)] bg-gradient-to-r from-sky-500/10 via-indigo-500/10 to-sky-500/10 py-14">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-6 px-4 text-center sm:flex-row sm:text-left">
          <div>
            <h2 className="font-display text-2xl font-bold">Ready to Investigate a Packaged Commodity?</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              Launch the interactive workspace or explore the 3 pre-built hackathon demonstration scenarios.
            </p>
          </div>
          <div className="flex gap-3">
            <Link to="/auth?demo=true"><Button size="lg">Open Demo Mode</Button></Link>
            <Link to="/auth"><Button variant="outline" size="lg">Create Account</Button></Link>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-[var(--border-subtle)] py-8 text-xs text-[var(--text-secondary)]">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 sm:flex-row sm:px-6">
          <div className="flex items-center gap-2">
            <ScanBarcode className="h-4 w-4 text-sky-400" />
            <span>NIYAM 360 • Autonomous Packaged Commodity Compliance Investigator (SIH26034)</span>
          </div>
          <div className="flex items-center gap-4">
            <span className="inline-flex items-center gap-1"><Globe2 className="h-3.5 w-3.5" /> Legal Metrology Rules, 2011</span>
            <span className="inline-flex items-center gap-1"><FileCheck2 className="h-3.5 w-3.5" /> Evidence-Driven RegTech</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
