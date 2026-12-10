import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'

export interface ScanStageItem {
  stage: string
  label: string
  status: string
  progress_pct: number
  timestamp: string
}

export interface ScanJobItem {
  scan_id: string
  user_id: number
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled'
  current_stage: string
  current_stage_label: string
  progress_pct: number
  stage_history: ScanStageItem[]
  mode: string
  language: string
  side: string
  barcode_hint?: string | null
  category_hint?: string | null
  original_filename?: string | null
  original_image_url: string
  enhanced_image_url?: string | null
  detected_barcode?: string | null
  product_name?: string | null
  investigation_id?: number | null
  result_payload?: any
  error_message?: string | null
  cancel_requested?: boolean
  created_at?: string | null
  updated_at?: string | null
  completed_at?: string | null
}

export interface ScanNotificationToast {
  id: string
  scanId: string
  status: 'completed' | 'failed'
  title: string
  message: string
}

interface StartScanOptions {
  mode: 'quick' | 'smart' | 'deep'
  side: string
  language?: string
  barcodeHint?: string
  categoryHint?: string
}

interface ScanJobsContextValue {
  jobs: ScanJobItem[]
  activeJobs: ScanJobItem[]
  selectedScanId: string | null
  selectedJob: ScanJobItem | null
  startingUpload: boolean
  notifications: ScanNotificationToast[]
  selectScan: (scanId: string | null) => Promise<void>
  startScanJob: (file: File, opts: StartScanOptions) => Promise<ScanJobItem>
  cancelScanJob: (scanId: string) => Promise<void>
  dismissJob: (scanId: string) => Promise<void>
  refreshJobs: () => Promise<void>
  dismissNotification: (id: string) => void
}

const ScanJobsContext = createContext<ScanJobsContextValue | null>(null)

export const ScanJobsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth()
  const [jobs, setJobs] = useState<ScanJobItem[]>([])
  const [detailsMap, setDetailsMap] = useState<Record<string, ScanJobItem>>({})
  const [selectedScanId, setSelectedScanId] = useState<string | null>(null)
  const [startingUpload, setStartingUpload] = useState(false)
  const [notifications, setNotifications] = useState<ScanNotificationToast[]>([])

  const prevStatusRef = useRef<Record<string, string>>({})
  const hydratedRef = useRef(false)
  const pendingUploadSigRef = useRef<string | null>(null)

  const storageKey = user ? `niyam360_active_scan_${user.id}` : null

  const persistSelectedId = useCallback(
    (scanId: string | null) => {
      setSelectedScanId(scanId)
      if (!storageKey) return
      if (scanId) localStorage.setItem(storageKey, scanId)
      else localStorage.removeItem(storageKey)
    },
    [storageKey],
  )

  const fetchJobDetail = useCallback(async (scanId: string) => {
    try {
      const full = await api.get<ScanJobItem>(`/api/scans/jobs/${encodeURIComponent(scanId)}`)
      setDetailsMap((prev) => ({ ...prev, [scanId]: full }))
      setJobs((prev) => prev.map((j) => (j.scan_id === scanId ? { ...j, ...full } : j)))
      return full
    } catch {
      return null
    }
  }, [])

  const selectScan = useCallback(
    async (scanId: string | null) => {
      persistSelectedId(scanId)
      if (scanId) {
        await fetchJobDetail(scanId)
      }
    },
    [fetchJobDetail, persistSelectedId],
  )

  const refreshJobs = useCallback(async () => {
    if (!user) return
    try {
      const res = await api.get<{ active_count: number; jobs: ScanJobItem[] }>('/api/scans/jobs?limit=25')
      const list = res.jobs || []

      // Detect status transitions into completed / failed for global completion notifications
      const prevMap = prevStatusRef.current
      const newlyFinished: ScanJobItem[] = []
      for (const j of list) {
        const oldStatus = prevMap[j.scan_id]
        if (hydratedRef.current && (oldStatus === 'queued' || oldStatus === 'processing') && (j.status === 'completed' || j.status === 'failed')) {
          newlyFinished.push(j)
        }
        prevMap[j.scan_id] = j.status
      }
      hydratedRef.current = true

      setJobs(list)

      if (newlyFinished.length > 0) {
        for (const fin of newlyFinished) {
          let detail = fin
          if (fin.status === 'completed') {
            const loaded = await fetchJobDetail(fin.scan_id)
            if (loaded) detail = loaded
          }
          const cov = detail.result_payload?.compliance_preview?.declaration_coverage
          setNotifications((prev) => [
            {
              id: `${fin.scan_id}-${Date.now()}`,
              scanId: fin.scan_id,
              status: fin.status === 'completed' ? 'completed' : 'failed',
              title:
                fin.status === 'completed'
                  ? `Scan Completed: ${fin.product_name || fin.original_filename || fin.scan_id}`
                  : `Scan Failed: ${fin.original_filename || fin.scan_id}`,
              message:
                fin.status === 'completed'
                  ? `${fin.detected_barcode ? `Barcode ${fin.detected_barcode} • ` : ''}${cov !== undefined ? `${cov}% label coverage` : 'Ready to inspect'}`
                  : fin.error_message || 'Background scan encountered an error.',
            },
            ...prev.slice(0, 4),
          ])
        }
      }
    } catch {
      // Transient polling errors are tolerated safely while active scan continues on backend
    }
  }, [fetchJobDetail, user])

  // Initial load on user login / browser reload
  useEffect(() => {
    if (!user) {
      setJobs([])
      setDetailsMap({})
      setSelectedScanId(null)
      setNotifications([])
      prevStatusRef.current = {}
      hydratedRef.current = false
      return
    }
    hydratedRef.current = false
    const savedId = storageKey ? localStorage.getItem(storageKey) : null
    api
      .get<{ active_count: number; jobs: ScanJobItem[] }>('/api/scans/jobs?limit=25')
      .then(async (res) => {
        const list = res.jobs || []
        for (const j of list) {
          prevStatusRef.current[j.scan_id] = j.status
        }
        hydratedRef.current = true
        setJobs(list)

        const candidate =
          (savedId && list.find((j) => j.scan_id === savedId)?.scan_id) ||
          list.find((j) => j.status === 'queued' || j.status === 'processing')?.scan_id ||
          list[0]?.scan_id ||
          null

        if (candidate) {
          persistSelectedId(candidate)
          await fetchJobDetail(candidate)
        }
      })
      .catch(() => {})
  }, [fetchJobDetail, persistSelectedId, storageKey, user])

  const activeJobs = useMemo(
    () => jobs.filter((j) => j.status === 'queued' || j.status === 'processing'),
    [jobs],
  )

  // Continuous background polling across all dashboard routes whenever any job is active
  useEffect(() => {
    if (!user || activeJobs.length === 0) return
    const timer = window.setInterval(() => {
      refreshJobs()
    }, 900)
    return () => window.clearInterval(timer)
  }, [activeJobs.length, refreshJobs, user])

  // Ensure selected completed job has full result_payload hydrated
  useEffect(() => {
    if (!selectedScanId) return
    const summary = jobs.find((j) => j.scan_id === selectedScanId)
    if (summary?.status === 'completed' && !detailsMap[selectedScanId]?.result_payload) {
      fetchJobDetail(selectedScanId)
    }
  }, [detailsMap, fetchJobDetail, jobs, selectedScanId])

  const startScanJob = useCallback(
    async (file: File, opts: StartScanOptions): Promise<ScanJobItem> => {
      const sig = `${file.name}:${file.size}:${file.lastModified}:${opts.mode}:${opts.side}`
      if (pendingUploadSigRef.current === sig) {
        // Prevent accidental duplicate concurrent upload of identical file event
        const activeMatch = jobs.find(
          (j) => (j.status === 'queued' || j.status === 'processing') && j.original_filename === file.name,
        )
        if (activeMatch) return activeMatch
      }
      pendingUploadSigRef.current = sig
      setStartingUpload(true)
      try {
        const reqKey = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
        const fd = new FormData()
        fd.append('file', file)
        fd.append('mode', opts.mode)
        fd.append('language', opts.language || 'en')
        fd.append('side', opts.side)
        fd.append('client_request_key', reqKey)
        if (opts.barcodeHint?.trim()) fd.append('barcode_hint', opts.barcodeHint.trim())
        if (opts.categoryHint?.trim()) fd.append('category_hint', opts.categoryHint.trim())

        const res = await api.post<{ job: ScanJobItem; duplicate_prevented?: boolean }>('/api/scans/jobs', fd)
        const job = res.job
        prevStatusRef.current[job.scan_id] = job.status
        hydratedRef.current = true
        setJobs((prev) => [job, ...prev.filter((p) => p.scan_id !== job.scan_id)])
        persistSelectedId(job.scan_id)
        return job
      } finally {
        setStartingUpload(false)
        pendingUploadSigRef.current = null
      }
    },
    [jobs, persistSelectedId],
  )

  const cancelScanJob = useCallback(
    async (scanId: string) => {
      const updated = await api.post<ScanJobItem>(`/api/scans/jobs/${encodeURIComponent(scanId)}/cancel`, {})
      prevStatusRef.current[scanId] = updated.status
      setJobs((prev) => prev.map((j) => (j.scan_id === scanId ? updated : j)))
      setDetailsMap((prev) => ({ ...prev, [scanId]: updated }))
    },
    [],
  )

  const dismissJob = useCallback(
    async (scanId: string) => {
      await api.delete(`/api/scans/jobs/${encodeURIComponent(scanId)}`)
      setJobs((prev) => prev.filter((j) => j.scan_id !== scanId))
      if (selectedScanId === scanId) {
        const remaining = jobs.filter((j) => j.scan_id !== scanId)
        persistSelectedId(remaining[0]?.scan_id || null)
      }
    },
    [jobs, persistSelectedId, selectedScanId],
  )

  const dismissNotification = useCallback((id: string) => {
    setNotifications((prev) => prev.filter((n) => n.id !== id))
  }, [])

  const selectedJob = useMemo(() => {
    if (!selectedScanId) return null
    const summary = jobs.find((j) => j.scan_id === selectedScanId)
    const detail = detailsMap[selectedScanId]
    if (!summary && !detail) return null
    return { ...(summary || {}), ...(detail || {}), ...(summary && summary.status !== detail?.status ? summary : {}) } as ScanJobItem
  }, [detailsMap, jobs, selectedScanId])

  return (
    <ScanJobsContext.Provider
      value={{
        jobs,
        activeJobs,
        selectedScanId,
        selectedJob,
        startingUpload,
        notifications,
        selectScan,
        startScanJob,
        cancelScanJob,
        dismissJob,
        refreshJobs,
        dismissNotification,
      }}
    >
      {children}
    </ScanJobsContext.Provider>
  )
}

export function useScanJobs() {
  const ctx = useContext(ScanJobsContext)
  if (!ctx) throw new Error('useScanJobs must be used inside ScanJobsProvider')
  return ctx
}
