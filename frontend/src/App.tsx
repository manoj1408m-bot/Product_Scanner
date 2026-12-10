import React, { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from '@/context/AuthContext'
import { ScanJobsProvider } from '@/context/ScanJobsContext'
import { ThemeProvider } from '@/context/ThemeContext'
import { DashboardLayout } from '@/components/layout/DashboardLayout'

const LandingPage = lazy(() => import('@/pages/LandingPage').then((m) => ({ default: m.LandingPage })))
const AuthPage = lazy(() => import('@/pages/AuthPage').then((m) => ({ default: m.AuthPage })))
const OverviewPage = lazy(() => import('@/pages/OverviewPage').then((m) => ({ default: m.OverviewPage })))
const InvestigationWorkspacePage = lazy(() =>
  import('@/pages/InvestigationWorkspacePage').then((m) => ({ default: m.InvestigationWorkspacePage })),
)
const LiveScannerPage = lazy(() => import('@/pages/LiveScannerPage').then((m) => ({ default: m.LiveScannerPage })))
const QuadLayerPage = lazy(() => import('@/pages/QuadLayerPage').then((m) => ({ default: m.QuadLayerPage })))
const DigitalTwinPage = lazy(() => import('@/pages/DigitalTwinPage').then((m) => ({ default: m.DigitalTwinPage })))
const LabelForensicsPage = lazy(() => import('@/pages/LabelForensicsPage').then((m) => ({ default: m.LabelForensicsPage })))
const BatchIntelligencePage = lazy(() =>
  import('@/pages/BatchIntelligencePage').then((m) => ({ default: m.BatchIntelligencePage })),
)
const ComplianceRepairStudioPage = lazy(() =>
  import('@/pages/ComplianceRepairStudioPage').then((m) => ({ default: m.ComplianceRepairStudioPage })),
)
const QuantityVerificationPage = lazy(() =>
  import('@/pages/QuantityVerificationPage').then((m) => ({ default: m.QuantityVerificationPage })),
)
const RegulatoryTimeMachinePage = lazy(() =>
  import('@/pages/RegulatoryTimeMachinePage').then((m) => ({ default: m.RegulatoryTimeMachinePage })),
)
const PredictiveIntelligencePage = lazy(() =>
  import('@/pages/PredictiveIntelligencePage').then((m) => ({ default: m.PredictiveIntelligencePage })),
)
const StressLabPage = lazy(() => import('@/pages/StressLabPage').then((m) => ({ default: m.StressLabPage })))
const InvestigationHistoryPage = lazy(() =>
  import('@/pages/InvestigationHistoryPage').then((m) => ({ default: m.InvestigationHistoryPage })),
)
const ReportsPage = lazy(() => import('@/pages/ReportsPage').then((m) => ({ default: m.ReportsPage })))
const RuleLibraryPage = lazy(() => import('@/pages/RuleLibraryPage').then((m) => ({ default: m.RuleLibraryPage })))
const SettingsPage = lazy(() => import('@/pages/SettingsPage').then((m) => ({ default: m.SettingsPage })))

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#070B14] text-sm text-slate-400">
        Verifying NIYAM 360 Session...
      </div>
    )
  }
  if (!user) return <Navigate to="/auth" replace />
  return <>{children}</>
}

const PageLoader = () => (
  <div className="flex min-h-[50vh] items-center justify-center text-sm text-[var(--text-secondary)]">
    Loading NIYAM 360 Module...
  </div>
)

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <ScanJobsProvider>
          <BrowserRouter>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/auth" element={<AuthPage />} />
              <Route
                path="/app"
                element={
                  <ProtectedRoute>
                    <DashboardLayout />
                  </ProtectedRoute>
                }
              >
                <Route index element={<OverviewPage />} />
                <Route path="investigate" element={<InvestigationWorkspacePage />} />
                <Route path="scanner" element={<LiveScannerPage />} />
                <Route path="quad-layer" element={<QuadLayerPage />} />
                <Route path="digital-twin" element={<DigitalTwinPage />} />
                <Route path="forensics" element={<LabelForensicsPage />} />
                <Route path="batches" element={<BatchIntelligencePage />} />
                <Route path="repair-studio" element={<ComplianceRepairStudioPage />} />
                <Route path="quantity" element={<QuantityVerificationPage />} />
                <Route path="time-machine" element={<RegulatoryTimeMachinePage />} />
                <Route path="predictive" element={<PredictiveIntelligencePage />} />
                <Route path="stress-lab" element={<StressLabPage />} />
                <Route path="history" element={<InvestigationHistoryPage />} />
                <Route path="reports" element={<ReportsPage />} />
                <Route path="rules" element={<RuleLibraryPage />} />
                <Route path="settings" element={<SettingsPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
          </BrowserRouter>
        </ScanJobsProvider>
      </AuthProvider>
    </ThemeProvider>
  )
}

export default App
