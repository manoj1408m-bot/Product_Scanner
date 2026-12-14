import React, { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { BrowserMultiFormatReader } from '@zxing/browser'
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  CheckCircle2,
  Eye,
  FileText,
  Flashlight,
  Layers,
  Loader2,
  Move,
  PlusSquare,
  RefreshCw,
  ScanBarcode,
  Search,
  SwitchCamera,
  UploadCloud,
  Wand2,
  WifiOff,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { api, resolveApiUrl } from '@/lib/api'
import { useAuth } from '@/context/AuthContext'
import { useScanJobs } from '@/context/ScanJobsContext'
import {
  cacheBarcodeLookup,
  compressImagePreservingReadability,
  deleteOfflineDraft,
  getCachedBarcodeLookup,
  getOfflineDrafts,
  saveOfflineDraft,
  type OfflineDraft,
} from '@/lib/offlineDb'
import { Badge, Button, Card, Input, Select } from '@/components/ui/primitives'
import { ProductProfilePanel } from '@/components/ProductProfilePanel'

type ScanMode = 'quick' | 'smart' | 'deep'
type ViewMode = 'compare' | 'original' | 'enhanced'

const SCAN_PIPELINE_STAGES: Array<{ key: string; label: string }> = [
  { key: 'uploaded', label: 'Image uploaded' },
  { key: 'enhancing', label: 'Image enhancement' },
  { key: 'barcode_detection', label: 'Barcode detection' },
  { key: 'ocr_extraction', label: 'OCR text extraction' },
  { key: 'internet_discovery', label: 'Internet product discovery' },
  { key: 'compliance_analysis', label: 'Compliance analysis' },
  { key: 'report_generation', label: 'Report generation' },
  { key: 'completed', label: 'Completed' },
]

function measureCanvasSharpness(canvas: HTMLCanvasElement): number {
  const sampleW = Math.min(320, canvas.width)
  const sampleH = Math.min(240, canvas.height)
  const tmp = document.createElement('canvas')
  tmp.width = sampleW
  tmp.height = sampleH
  const ctx = tmp.getContext('2d')
  if (!ctx) return 0
  ctx.drawImage(canvas, 0, 0, sampleW, sampleH)
  const data = ctx.getImageData(0, 0, sampleW, sampleH).data
  let energy = 0
  for (let y = 1; y < sampleH - 1; y++) {
    for (let x = 1; x < sampleW - 1; x++) {
      const idx = (y * sampleW + x) * 4
      const c = data[idx] * 0.299 + data[idx + 1] * 0.587 + data[idx + 2] * 0.114
      const r = data[idx + 4] * 0.299 + data[idx + 5] * 0.587 + data[idx + 6] * 0.114
      const d = data[idx + sampleW * 4] * 0.299 + data[idx + sampleW * 4 + 1] * 0.587 + data[idx + sampleW * 4 + 2] * 0.114
      const dx = r - c
      const dy = d - c
      energy += dx * dx + dy * dy
    }
  }
  return energy / (sampleW * sampleH)
}

function verificationTone(status: string): 'success' | 'info' | 'warning' | 'danger' | 'neutral' {
  switch (status) {
    case 'Detected reliably':
      return 'success' // Green
    case 'Recovered through enhancement':
    case 'External database information':
      return 'info' // Blue
    case 'Low confidence':
      return 'warning' // Yellow
    case 'Potential violation':
      return 'danger' // Red
    case 'Unreadable':
    case 'Not detected':
    default:
      return 'neutral' // Grey
  }
}

export const LiveScannerPage: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { user } = useAuth()
  const { jobs, selectedScanId, selectedJob, selectScan, startScanJob, cancelScanJob } = useScanJobs()
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const zxingRef = useRef<BrowserMultiFormatReader | null>(null)
  const lastFileRef = useRef<File | null>(null)
  const extraUploadRef = useRef<HTMLInputElement | null>(null)
  const lastAutoBarcodeRef = useRef<string>('')
  const lookupAbortRef = useRef<AbortController | null>(null)
  const lookupSeqRef = useRef<number>(0)
  const hydratedScanIdRef = useRef<string | null>(null)

  const [cameraActive, setCameraActive] = useState(false)
  const [cameraError, setCameraError] = useState('')
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([])
  const [selectedDeviceId, setSelectedDeviceId] = useState('')
  const [facingMode, setFacingMode] = useState<'environment' | 'user'>('environment')
  const [torchOn, setTorchOn] = useState(false)
  const [burstMode, setBurstMode] = useState(true)
  const [cameraResolutionInfo, setCameraResolutionInfo] = useState('')

  const [scanMode, setScanMode] = useState<ScanMode>('smart')
  const [autoEnhance, setAutoEnhance] = useState(true)
  const [capturedSide, setCapturedSide] = useState('front')
  const [barcode, setBarcode] = useState('')
  const [barcodeResult, setBarcodeResult] = useState<any>(null)

  const [scanResult, setScanResult] = useState<any>(null)
  const [nameSearchQuery, setNameSearchQuery] = useState('')
  const [alternativeMatches, setAlternativeMatches] = useState<any[]>([])
  const [selectedMatch, setSelectedMatch] = useState<any>(null)
  const [searchStatusMsg, setSearchStatusMsg] = useState('')
  const [offlineSaved, setOfflineSaved] = useState(false)
  const [drafts, setDrafts] = useState<OfflineDraft[]>([])
  const [busy, setBusy] = useState(false)
  const [barcodeBusy, setBarcodeBusy] = useState(false)
  const [barcodeStages, setBarcodeStages] = useState<Array<{ step: string; message: string; status: string }>>([])
  const [profileOrigin, setProfileOrigin] = useState<'barcode' | 'scan'>('barcode')

  // Recovery Studio Viewer Controls
  const [viewMode, setViewMode] = useState<ViewMode>('compare')
  const [sliderPct, setSliderPct] = useState(50)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [showBoxes, setShowBoxes] = useState(true)
  const [showAllFields, setShowAllFields] = useState(false)
  const [showTechnicalDetails, setShowTechnicalDetails] = useState(false)

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    setCameraActive(false)
  }

  const refreshDrafts = () => {
    getOfflineDrafts().then(setDrafts).catch(() => {})
  }

  useEffect(() => {
    refreshDrafts()
    if (navigator.mediaDevices?.enumerateDevices) {
      navigator.mediaDevices
        .enumerateDevices()
        .then((devs) => setCameras(devs.filter((d) => d.kind === 'videoinput')))
        .catch(() => {})
    }
    return () => {
      stopCamera()
    }
  }, [])

  // Sync URL ?scanId= query param with persistent ScanJobsContext
  const urlScanId = searchParams.get('scanId')
  useEffect(() => {
    if (urlScanId && urlScanId !== selectedScanId) {
      selectScan(urlScanId)
    }
  }, [selectScan, selectedScanId, urlScanId])

  const resetActiveScanState = () => {
    lookupAbortRef.current?.abort()
    lookupSeqRef.current += 1
    lastAutoBarcodeRef.current = ''
    hydratedScanIdRef.current = null
    setBarcode('')
    setBarcodeResult(null)
    setBarcodeStages([])
    setScanResult(null)
    setAlternativeMatches([])
    setSelectedMatch(null)
    setSearchStatusMsg('')
    setNameSearchQuery('')
    setCameraError('')
    setOfflineSaved(false)
  }

  // Restore scan results / barcode / matches automatically whenever selectedJob finishes or loads from backend
  useEffect(() => {
    if (!selectedJob) return
    if (selectedJob.status === 'completed' && selectedJob.result_payload) {
      if (hydratedScanIdRef.current !== selectedJob.scan_id) {
        hydratedScanIdRef.current = selectedJob.scan_id
        const res = selectedJob.result_payload
        setScanResult(res)
        setProfileOrigin('scan')
        setAlternativeMatches(res.alternative_matches?.matches || [])
        setSearchStatusMsg(res.alternative_matches?.status_message || '')
        setSelectedMatch(null)

        const ocrName = res.structured_fields?.product_name?.value || ''
        setNameSearchQuery(ocrName)

        const resolvedBc =
          res.barcode_recovery?.detected && res.barcode_recovery?.barcode
            ? res.barcode_recovery.barcode
            : selectedJob.detected_barcode || ''
        setBarcode(resolvedBc)
        setBarcodeResult(res.barcode_lookup || null)
        setBarcodeStages(
          Array.isArray(res.barcode_lookup?.processing_stages) ? res.barcode_lookup.processing_stages : [],
        )
      }
    } else if (selectedJob.status === 'queued' || selectedJob.status === 'processing') {
      // Clear stale previous scan & barcode output while viewing an active in-progress job
      if (hydratedScanIdRef.current !== selectedJob.scan_id) {
        hydratedScanIdRef.current = selectedJob.scan_id
        setScanResult(null)
        setBarcodeResult(null)
        setBarcodeStages([])
        setAlternativeMatches([])
        setSelectedMatch(null)
        setSearchStatusMsg('')
        setNameSearchQuery('')
        setBarcode(selectedJob.detected_barcode || '')
      }
    } else if (selectedJob.status === 'failed' || selectedJob.status === 'cancelled') {
      if (hydratedScanIdRef.current !== selectedJob.scan_id) {
        hydratedScanIdRef.current = selectedJob.scan_id
        setScanResult(null)
        setBarcodeResult(null)
        setBarcodeStages([])
        setAlternativeMatches([])
        setSelectedMatch(null)
        setBarcode(selectedJob.detected_barcode || '')
      }
    }
  }, [selectedJob])

  const startCamera = async (overrideDeviceId?: string) => {
    setCameraError('')
    try {
      stopCamera()
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraError('Browser camera API unavailable. Use drag-and-drop image upload or manual barcode entry.')
        return
      }
      const videoConstraints: MediaTrackConstraints = overrideDeviceId
        ? { deviceId: { exact: overrideDeviceId }, width: { ideal: 1920 }, height: { ideal: 1080 } }
        : { facingMode: { ideal: facingMode }, width: { ideal: 1920 }, height: { ideal: 1080 } }

      const stream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints })
      streamRef.current = stream
      const track = stream.getVideoTracks()[0]

      // Request continuous autofocus, exposure & white balance where supported
      if (track?.applyConstraints) {
        try {
          await track.applyConstraints({
            advanced: [
              { focusMode: 'continuous' } as any,
              { exposureMode: 'continuous' } as any,
              { whiteBalanceMode: 'continuous' } as any,
            ],
          })
        } catch {
          // Gracefully ignore unsupported advanced constraints
        }
      }

      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
        const settings = track?.getSettings?.()
        if (settings?.width && settings?.height) {
          setCameraResolutionInfo(`${settings.width} × ${settings.height}`)
        }
      }
      setCameraActive(true)

      if (!zxingRef.current) zxingRef.current = new BrowserMultiFormatReader()
      zxingRef.current.decodeFromVideoElement(videoRef.current!, (result) => {
        if (result) {
          const decodedText = result.getText()
          setBarcode(decodedText)
          if (decodedText && decodedText !== lastAutoBarcodeRef.current) {
            lastAutoBarcodeRef.current = decodedText
            handleBarcodeLookup(decodedText)
          }
        }
      })
    } catch (err: any) {
      setCameraError(
        err?.name === 'NotAllowedError'
          ? 'Camera permission denied. Please allow camera access or upload label images directly.'
          : 'Unable to access camera device. Use drag-and-drop upload or manual barcode entry.',
      )
    }
  }

  const toggleTorch = async () => {
    const track = streamRef.current?.getVideoTracks()?.[0]
    if (!track) return
    try {
      await track.applyConstraints({ advanced: [{ torch: !torchOn } as any] })
      setTorchOn((v) => !v)
    } catch {
      setCameraError('Flashlight/torch is not supported on this device/browser.')
    }
  }

  const handleBarcodeLookup = async (codeOverride?: string, forceRefresh = false) => {
    const target = (codeOverride ?? barcode).trim()
    if (!target) return
    lookupAbortRef.current?.abort()
    const controller = new AbortController()
    lookupAbortRef.current = controller
    const seq = ++lookupSeqRef.current

    setBarcodeBusy(true)
    setBusy(true)
    setScanResult(null)
    setBarcodeResult(null)
    setSelectedMatch(null)
    setAlternativeMatches([])
    setSearchStatusMsg('')
    setProfileOrigin('barcode')
    setBarcodeStages([{ step: 'detected', message: 'Barcode detected.', status: 'completed' }])
    try {
      if (!navigator.onLine) {
        const cached = await getCachedBarcodeLookup(target)
        if (seq !== lookupSeqRef.current) return
        setBarcodeResult(
          cached || {
            barcode: target,
            is_available: false,
            source_name: 'Offline Cache Miss',
            raw_payload: { message: 'Offline mode: barcode lookup queued for sync.' },
          },
        )
        return
      }

      let finalRes: any = null
      try {
        await api.streamGet(
          `/api/products/lookup/${encodeURIComponent(target)}/stream?refresh=${forceRefresh ? 'true' : 'false'}`,
          {
            signal: controller.signal,
            onEvent: (evName, data) => {
              if (seq !== lookupSeqRef.current) return
              if (evName === 'stage') {
                setBarcodeStages((prev) => {
                  const idx = prev.findIndex((p) => p.step === data.step)
                  if (idx >= 0) {
                    const copy = [...prev]
                    copy[idx] = data
                    return copy
                  }
                  return [...prev, data]
                })
              } else if (evName === 'result') {
                finalRes = data
              } else if (evName === 'error') {
                throw new Error(data.detail || 'Barcode discovery stream failed.')
              }
            },
          },
        )
      } catch (streamErr: any) {
        if (controller.signal.aborted || seq !== lookupSeqRef.current) return
        // Clean fallback to non-streaming endpoint if proxy/stream interrupted
        if (!finalRes) {
          finalRes = await api.get<any>(
            `/api/products/lookup/${encodeURIComponent(target)}?refresh=${forceRefresh ? 'true' : 'false'}`,
          )
        } else {
          throw streamErr
        }
      }

      if (seq !== lookupSeqRef.current || !finalRes) return
      setBarcodeResult(finalRes)
      if (Array.isArray(finalRes.processing_stages)) {
        setBarcodeStages(finalRes.processing_stages)
      }
      await cacheBarcodeLookup(target, finalRes)
    } catch (e: any) {
      if (controller.signal.aborted || seq !== lookupSeqRef.current) return
      setBarcodeResult({ barcode: target, is_available: false, source_name: 'Lookup Error', raw_payload: { message: e.message } })
    } finally {
      if (seq === lookupSeqRef.current) {
        setBarcodeBusy(false)
        setBusy(false)
      }
    }
  }

  const captureFullResolutionCanvas = (): HTMLCanvasElement | null => {
    const v = videoRef.current
    if (!v || !v.videoWidth || !v.videoHeight) return null
    const canvas = document.createElement('canvas')
    // Use actual native video sensor dimensions, never displayed CSS dimensions
    canvas.width = v.videoWidth
    canvas.height = v.videoHeight
    const ctx = canvas.getContext('2d')
    if (!ctx) return null
    ctx.drawImage(v, 0, 0, canvas.width, canvas.height)
    return canvas
  }

  const captureFrameFromVideo = async () => {
    const track = streamRef.current?.getVideoTracks()?.[0]
    setCameraError('')

    // 1. Prefer native ImageCapture.takePhoto() for full sensor resolution when single shot
    if (!burstMode && track && typeof (window as any).ImageCapture === 'function') {
      try {
        const ic = new (window as any).ImageCapture(track)
        const blob: Blob = await ic.takePhoto()
        const file = new File([blob], `capture_${capturedSide}_full.jpg`, { type: blob.type || 'image/jpeg' })
        await runRecoveryPipeline(file, autoEnhance ? scanMode : 'quick')
        return
      } catch {
        // Fallback cleanly to full-res canvas below
      }
    }

    // 2. Burst capture mode: capture 4 rapid frames and auto-select sharpest frame
    const framesToCapture = burstMode ? 4 : 1
    let bestCanvas: HTMLCanvasElement | null = null
    let bestScore = -1

    for (let i = 0; i < framesToCapture; i++) {
      const c = captureFullResolutionCanvas()
      if (c) {
        const score = measureCanvasSharpness(c)
        if (score > bestScore) {
          bestScore = score
          bestCanvas = c
        }
      }
      if (i < framesToCapture - 1) {
        await new Promise((r) => setTimeout(r, 110))
      }
    }

    if (!bestCanvas) {
      setCameraError('Camera frame not ready yet. Please wait a moment and try again.')
      return
    }

    bestCanvas.toBlob(
      async (blob) => {
        if (!blob) return
        const file = new File([blob], `capture_${capturedSide}.png`, { type: 'image/png' })
        await runRecoveryPipeline(file, autoEnhance ? scanMode : 'quick')
      },
      'image/png',
    )
  }

  const runRecoveryPipeline = async (file: File, modeOverride?: ScanMode) => {
    lastFileRef.current = file
    const effectiveMode = modeOverride || (autoEnhance ? scanMode : 'quick')
    // Clear ALL prior product/barcode/pricing/nutrition/compliance state before starting new scan
    resetActiveScanState()

    try {
      if (!navigator.onLine) {
        const prepared = await compressImagePreservingReadability(file)
        const reader = new FileReader()
        reader.onload = async () => {
          await saveOfflineDraft({
            id: `draft-${Date.now()}`,
            title: 'Offline Scan (Pending Barcode Decode)',
            barcode: '',
            packageShape: 'box',
            notes: 'Captured offline in AI Image Recovery Studio',
            images: [{ side: capturedSide, filename: prepared.name, dataUrl: String(reader.result), capturedAt: new Date().toISOString() }],
            createdAt: new Date().toISOString(),
            synced: false,
          })
          refreshDrafts()
        }
        reader.readAsDataURL(prepared)
        setOfflineSaved(true)
        return
      }

      // Never pass prior scan barcodeHint into a fresh image upload; backend decodes directly from image
      const job = await startScanJob(file, {
        mode: effectiveMode,
        side: capturedSide,
        language: 'en',
      })
      setSearchParams({ scanId: job.scan_id }, { replace: true })
    } catch (err: any) {
      setCameraError(err.message || 'Unable to start background scan job.')
    }
  }

  const rerunFromStoredImage = async (modeOverride: ScanMode) => {
    if (lastFileRef.current) {
      await runRecoveryPipeline(lastFileRef.current, modeOverride)
      return
    }
    const imgUrl = selectedJob?.original_image_url || scanResult?.original_image_url
    if (!imgUrl) return
    setBusy(true)
    try {
      const blob = await api.downloadBlob(imgUrl)
      const file = new File([blob], selectedJob?.original_filename || 'rescan.png', { type: blob.type || 'image/png' })
      await runRecoveryPipeline(file, modeOverride)
    } catch (e: any) {
      setCameraError(e.message || 'Unable to reload image for re-scan.')
    } finally {
      setBusy(false)
    }
  }

  const handleSearchByProductName = async () => {
    const qName = nameSearchQuery.trim() || scanResult?.structured_fields?.product_name?.value || ''
    const qBrand = scanResult?.structured_fields?.brand_name?.value || ''
    if (!qName && !qBrand) {
      setSearchStatusMsg('Enter a product name or run OCR on a label image first.')
      return
    }
    setBusy(true)
    try {
      const res = await api.post<any>('/api/products/search', {
        product_name: qName,
        brand: qBrand,
        category: scanResult?.classification?.predicted_category || '',
        net_quantity: scanResult?.structured_fields?.net_quantity?.value || '',
      })
      setAlternativeMatches(res.matches || [])
      setSearchStatusMsg(res.status_message || '')
    } catch (err: any) {
      setSearchStatusMsg(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSelectAlternativeMatch = async (match: any) => {
    setSelectedMatch(match)
    if (match.barcode) {
      setBarcode(match.barcode)
      try {
        const full = await api.get<any>(`/api/products/lookup/${encodeURIComponent(match.barcode)}`)
        if (full?.is_available) {
          setBarcodeResult(full)
          return
        }
      } catch {
        // fallback cleanly to candidate match fields below
      }
    }
    setBarcodeResult({
      barcode: match.barcode || 'NO-BARCODE',
      barcode_format: 'Matched via Name/Brand',
      source_name: match.source_name,
      is_available: true,
      is_simulated: Boolean(match.is_simulated),
      product_name: match.product_name,
      brand: match.brand,
      category: match.category,
      quantity: match.quantity,
      ingredients_text: match.ingredients_text,
      country_of_origin: match.country_of_origin,
      status_message: `Selected candidate match from ${match.source_name} (requires visual verification against package).`,
      profile: {
        identified: true,
        compliance_banner: 'Product identified via candidate match. Physical label compliance has not yet been verified.',
        basic: {
          product_name: match.product_name,
          brand: match.brand,
          category: match.category || 'Unclassified',
          net_quantity: match.quantity,
          barcode: match.barcode || null,
          image_front_url: match.image_url,
        },
        pricing: { status_message: 'Reference MRP unavailable. Scan the printed MRP for exact verification.', price_records: [] },
        manufacturer: { country_of_origin: match.country_of_origin },
        food: { ingredients_text: match.ingredients_text, nutriments: match.nutriments || {} },
        batch: { source: 'Not encoded in name match' },
        sources: [{ provider: match.source_name, verification_status: 'database_verified' }],
        conflicts: [],
        field_provenance: {},
      },
    })
  }

  const handleGenerateDirectReport = async () => {
    setBusy(true)
    setCameraError('')
    try {
      let invId = selectedJob?.investigation_id || scanResult?.investigation_id
      if (!invId) {
        if (!lastFileRef.current) return
        const prodTitle =
          scanResult?.structured_fields?.product_name?.value ||
          selectedMatch?.product_name ||
          barcodeResult?.product_name ||
          `Scanned Commodity (${barcode || 'OCR Identification'})`

        const inv = await api.post<any>('/api/investigations', {
          title: prodTitle,
          barcode: barcode.trim() || null,
          package_shape: 'box',
          category_hint: scanResult?.classification?.predicted_category || undefined,
        })

        const fd = new FormData()
        fd.append('side', capturedSide)
        fd.append('mode', scanMode)
        fd.append('file', lastFileRef.current)
        await api.post(`/api/investigations/${inv.id}/images`, fd)
        await api.post(`/api/investigations/${inv.id}/evaluate`)
        invId = inv.id
      }

      const rtype = user?.role === 'inspector' || user?.role === 'admin' ? 'inspector_reviewed' : 'preliminary_automated'
      const rep = await api.post<any>('/api/reports/generate', { investigation_id: invId, report_type: rtype })
      const blob = await api.downloadBlob(rep.download_url)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${rep.report_code}.pdf`
      a.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      setCameraError(err.message || 'Report generation failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleBarcodeRecoverOnly = async () => {
    const imgUrl = selectedJob?.original_image_url || scanResult?.original_image_url
    if (!lastFileRef.current && !imgUrl) return
    setBusy(true)
    setCameraError('')
    try {
      let fileToUse = lastFileRef.current
      if (!fileToUse && imgUrl) {
        const blob = await api.downloadBlob(imgUrl)
        fileToUse = new File([blob], selectedJob?.original_filename || 'recover.png', { type: blob.type || 'image/png' })
      }
      if (!fileToUse) return
      const fd = new FormData()
      fd.append('file', fileToUse)
      const res = await api.post<any>('/api/barcode/recover', fd)
      if (res.recovery?.detected && res.recovery?.barcode) {
        setBarcode(res.recovery.barcode)
        setBarcodeResult(res.lookup || null)
        if (Array.isArray(res.lookup?.processing_stages)) {
          setBarcodeStages(res.lookup.processing_stages)
        }
      } else {
        setBarcode('')
        setBarcodeResult(null)
        setBarcodeStages([])
        setCameraError('Barcode could not be decoded from the current image. Try Deep Scan or manual GTIN entry.')
      }
    } catch (e: any) {
      setCameraError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleContinueInvestigation = async () => {
    const existingInvId = selectedJob?.investigation_id || scanResult?.investigation_id
    if (existingInvId) {
      navigate(`/app/investigate?id=${existingInvId}`)
      return
    }
    if (!lastFileRef.current) return
    setBusy(true)
    setCameraError('')
    try {
      const prodTitle =
        scanResult?.structured_fields?.product_name?.value ||
        barcodeResult?.product_name ||
        `Scanned Commodity (${barcode || 'Image Recovery'})`

      const inv = await api.post<any>('/api/investigations', {
        title: prodTitle,
        barcode: barcode.trim() || null,
        package_shape: 'box',
        category_hint: scanResult?.classification?.predicted_category || undefined,
      })

      const fd = new FormData()
      fd.append('side', capturedSide)
      fd.append('mode', scanMode)
      fd.append('file', lastFileRef.current)
      await api.post(`/api/investigations/${inv.id}/images`, fd)
      await api.post(`/api/investigations/${inv.id}/evaluate`)
      navigate(`/app/investigate?id=${inv.id}`)
    } catch (err: any) {
      setCameraError(err.message || 'Failed to launch investigation.')
    } finally {
      setBusy(false)
    }
  }

  const handleSyncDraft = async (draft: OfflineDraft) => {
    if (!navigator.onLine) return
    setBusy(true)
    try {
      const inv = await api.post<any>('/api/investigations', {
        title: draft.title,
        barcode: draft.barcode || null,
        package_shape: draft.packageShape,
        notes: draft.notes,
      })
      for (const im of draft.images) {
        const res = await fetch(im.dataUrl)
        const blob = await res.blob()
        const fd = new FormData()
        fd.append('side', im.side)
        fd.append('file', new File([blob], im.filename, { type: 'image/jpeg' }))
        await api.post(`/api/investigations/${inv.id}/images`, fd)
      }
      await deleteOfflineDraft(draft.id)
      refreshDrafts()
      navigate(`/app/investigate?id=${inv.id}`)
    } catch (e: any) {
      setCameraError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const detectedCount = scanResult ? Object.keys(scanResult.structured_fields || {}).length : 0
  const fieldRows: any[] = (scanResult?.field_details || []).filter((f: any) =>
    showAllFields ? true : f.verification_status !== 'Not detected',
  )

  return (
    <div className="space-y-6">
      {/* Header + Scan Mode Controls */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-sky-400">NIYAM 360</span>
          <h1 className="font-display text-2xl sm:text-[28px] font-semibold">Product Scanner &amp; Evidence Capture</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Capture or upload packaging images, decode barcodes, extract printed declarations, and verify identity.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-1 text-xs">
            {([
              ['quick', 'Quick Scan'],
              ['smart', 'Smart Scan'],
              ['deep', 'Deep Scan'],
            ] as const).map(([m, lbl]) => (
              <button
                key={m}
                type="button"
                onClick={() => setScanMode(m)}
                className={`rounded-md px-3 py-1.5 font-medium cursor-pointer transition ${
                  scanMode === m ? 'bg-sky-500 text-slate-950 font-semibold' : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => setAutoEnhance((v) => !v)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer ${
              autoEnhance ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400' : 'border-[var(--border-subtle)] text-[var(--text-secondary)]'
            }`}
          >
            Auto Enhance: {autoEnhance ? 'ON' : 'OFF'}
          </button>
        </div>
      </div>

      {/* 6-Step Guided Workflow */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { step: '1. Provide Evidence', active: Boolean(scanResult || barcodeResult || selectedJob || barcode.trim()) },
          { step: '2. Detect Barcode', active: Boolean(barcode.trim() || scanResult?.product_profile?.basic?.barcode) },
          { step: '3. Identify Product', active: Boolean(barcodeResult?.profile || scanResult?.product_profile) },
          { step: '4. Reference Lookup', active: Boolean(barcodeResult?.profile?.sources?.length || scanResult?.product_profile?.sources?.length) },
          { step: '5. Verify Identity', active: Boolean((barcodeResult?.profile?.identified || scanResult?.product_profile?.identified) && !barcodeResult?.profile?.identity_conflict && !scanResult?.product_profile?.identity_conflict) },
          { step: '6. Start Investigation', active: Boolean(scanResult || barcodeResult?.profile?.identified) },
        ].map((item) => (
          <div
            key={item.step}
            className={`rounded-md border px-2.5 py-2 text-[11px] font-medium ${
              item.active
                ? 'border-sky-500/40 bg-sky-500/10 text-sky-300'
                : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-[var(--text-secondary)]'
            }`}
          >
            {item.step}
          </div>
        ))}
      </div>

      {/* Camera Capture & Barcode Panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Select value={capturedSide} onChange={(e) => setCapturedSide(e.target.value)} className="w-36">
                <option value="front">Front Label</option>
                <option value="back">Rear / Back</option>
                <option value="left">Left Side</option>
                <option value="right">Right Side</option>
                <option value="top">Top</option>
                <option value="bottom">Bottom</option>
              </Select>
              {!cameraActive ? (
                <Button size="sm" onClick={() => startCamera(selectedDeviceId || undefined)}>
                  <Camera className="h-4 w-4" /> Start HD Camera
                </Button>
              ) : (
                <Button size="sm" variant="danger" onClick={stopCamera}>Stop Camera</Button>
              )}
              <button
                type="button"
                onClick={() => setBurstMode((v) => !v)}
                className={`rounded-lg border px-2.5 py-1.5 text-xs cursor-pointer ${
                  burstMode ? 'border-sky-500/40 bg-sky-500/15 text-sky-300' : 'border-[var(--border-subtle)] text-[var(--text-secondary)]'
                }`}
                title="Captures 4 rapid frames and auto-selects the sharpest frame"
              >
                Burst Best-Frame: {burstMode ? 'ON' : 'OFF'}
              </button>
            </div>

            {cameraActive && (
              <div className="flex items-center gap-2">
                {cameraResolutionInfo && (
                  <span className="font-mono-tech text-[11px] text-emerald-400">{cameraResolutionInfo}</span>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    const next = facingMode === 'environment' ? 'user' : 'environment'
                    setFacingMode(next)
                    startCamera()
                  }}
                >
                  <SwitchCamera className="h-4 w-4" />
                </Button>
                <Button size="sm" variant="outline" onClick={toggleTorch}>
                  <Flashlight className="h-4 w-4" />
                </Button>
              </div>
            )}
          </div>

          {cameras.length > 1 && (
            <Select
              value={selectedDeviceId}
              onChange={(e) => {
                setSelectedDeviceId(e.target.value)
                if (cameraActive) startCamera(e.target.value)
              }}
              className="text-xs"
            >
              <option value="">Auto Select Camera (Rear Preferred)</option>
              {cameras.map((cam, idx) => (
                <option key={cam.deviceId} value={cam.deviceId}>
                  {cam.label || `Camera ${idx + 1}`}
                </option>
              ))}
            </Select>
          )}

          {cameraError && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-300">
              <AlertTriangle className="h-4 w-4 shrink-0" /> {cameraError}
            </div>
          )}

          <div className="relative h-64 w-full overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-slate-950">
            <video ref={videoRef} className="h-full w-full object-cover" muted playsInline />
            {!cameraActive && (
              <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center text-xs text-slate-400">
                <Camera className="mb-2 h-8 w-8 text-sky-400" />
                Click <strong>Start HD Camera</strong> (1920×1080 + autofocus + burst best-frame), or drop any product image below.
              </div>
            )}
            {cameraActive && (
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <div className="h-40 w-72 rounded-xl border-2 border-dashed border-sky-400/80 shadow-[0_0_0_9999px_rgba(7,11,20,0.32)]" />
                <span className="mt-2 rounded bg-slate-950/85 px-2.5 py-0.5 font-mono-tech text-[11px] text-sky-300">
                  Full Sensor Capture • Barcode + Declaration Reticle
                </span>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {cameraActive && (
              <Button onClick={captureFrameFromVideo} disabled={busy}>
                <Camera className="h-4 w-4" /> Capture & Recover ({scanMode.toUpperCase()})
              </Button>
            )}
            <label
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                const f = e.dataTransfer.files?.[0]
                if (f) runRecoveryPipeline(f)
              }}
              className="flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed border-sky-500/40 bg-sky-500/5 px-4 py-2.5 text-xs text-sky-300 hover:bg-sky-500/10"
            >
              <UploadCloud className="h-4 w-4" /> Drag & Drop or Upload Label Image (Full Resolution)
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) runRecoveryPipeline(f)
                  e.target.value = ''
                }}
              />
            </label>
          </div>

          {/* Multi-Scan Persistent Queue Strip */}
          {jobs.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                Persistent Background Scans ({jobs.length})
              </div>
              <div className="flex gap-2 overflow-x-auto pb-1">
                {jobs.slice(0, 6).map((j) => {
                  const isSel = selectedJob?.scan_id === j.scan_id
                  const isAct = j.status === 'queued' || j.status === 'processing'
                  return (
                    <button
                      key={j.scan_id}
                      type="button"
                      onClick={() => {
                        hydratedScanIdRef.current = null
                        setSearchParams({ scanId: j.scan_id }, { replace: true })
                        selectScan(j.scan_id)
                      }}
                      className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-left text-[11px] cursor-pointer transition ${
                        isSel
                          ? 'border-sky-400 bg-sky-500/15 text-sky-200'
                          : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)] text-[var(--text-secondary)] hover:border-sky-500/40'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-semibold">
                        {isAct && <Loader2 className="h-3 w-3 animate-spin text-sky-400" />}
                        <span className="max-w-[140px] truncate">{j.product_name || j.original_filename || j.scan_id}</span>
                      </div>
                      <div className="font-mono-tech text-[10px] opacity-80">
                        {isAct ? `${j.current_stage_label} (${j.progress_pct}%)` : j.status.toUpperCase()}
                      </div>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {/* Real-Time Backend Persistent Progress Indicator */}
          {selectedJob && (selectedJob.status === 'queued' || selectedJob.status === 'processing' || selectedJob.status === 'failed' || selectedJob.status === 'cancelled') && (
            <div
              className={`rounded-xl border p-3.5 space-y-2.5 ${
                selectedJob.status === 'failed'
                  ? 'border-rose-500/40 bg-rose-500/10'
                  : selectedJob.status === 'cancelled'
                    ? 'border-amber-500/40 bg-amber-500/10'
                    : 'border-sky-500/30 bg-sky-500/5'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  {(selectedJob.status === 'queued' || selectedJob.status === 'processing') ? (
                    <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 text-amber-400" />
                  )}
                  <span className="font-semibold">
                    {selectedJob.current_stage_label}
                  </span>
                  <span className="font-mono-tech text-[11px] text-[var(--text-secondary)]">
                    ({selectedJob.scan_id})
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-mono-tech font-bold text-sky-300">{selectedJob.progress_pct}%</span>
                  {(selectedJob.status === 'queued' || selectedJob.status === 'processing') ? (
                    <Button size="sm" variant="outline" onClick={() => cancelScanJob(selectedJob.scan_id)}>
                      <X className="h-3.5 w-3.5" /> Cancel
                    </Button>
                  ) : (
                    <Button size="sm" variant="outline" onClick={() => rerunFromStoredImage(scanMode)} disabled={busy}>
                      <RefreshCw className="h-3.5 w-3.5" /> Retry Scan
                    </Button>
                  )}
                </div>
              </div>

              {selectedJob.error_message && (
                <div className="text-xs text-rose-300">{selectedJob.error_message}</div>
              )}

              <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-8">
                {SCAN_PIPELINE_STAGES.map((st, idx) => {
                  const curIdx = SCAN_PIPELINE_STAGES.findIndex((s) => s.key === selectedJob.current_stage)
                  const done = selectedJob.status === 'completed' || (curIdx >= 0 && idx <= curIdx)
                  return (
                    <div key={st.key} title={st.label} className="space-y-1">
                      <div className={`h-1.5 rounded-full transition ${done ? 'bg-sky-400' : 'bg-slate-700'}`} />
                      <div className="truncate text-[10px] text-[var(--text-secondary)]">{st.label}</div>
                    </div>
                  )
                })}
              </div>

              {selectedJob.original_image_url && (
                <div className="flex items-center gap-3 pt-1 text-xs text-[var(--text-secondary)]">
                  <img
                    src={resolveApiUrl(selectedJob.enhanced_image_url || selectedJob.original_image_url)}
                    alt="Active scan preview"
                    className="h-12 w-12 rounded border border-[var(--border-subtle)] object-cover bg-slate-950"
                  />
                  <div>
                    <div className="font-medium text-[var(--text-primary)]">{selectedJob.original_filename}</div>
                    <div>Runs independently on backend — you can freely switch dashboard tabs.</div>
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>

        {/* Barcode / GTIN Recovery & Hybrid DB Lookup */}
        <Card className="lg:col-span-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-bold">Barcode / GTIN Recovery & Lookup</h2>
            {scanResult && (
              <Button size="sm" variant="outline" onClick={handleBarcodeRecoverOnly} disabled={busy}>
                <ScanBarcode className="h-3.5 w-3.5" /> Scan Barcode
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            <Input
              value={barcode}
              onChange={(e) => setBarcode(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleBarcodeLookup()
              }}
              placeholder="Auto-filled on decode, or enter GTIN..."
              className="font-mono-tech"
            />
            <Button onClick={() => handleBarcodeLookup()} disabled={busy || barcodeBusy}>
              Lookup
            </Button>
            {barcode.trim() && (
              <Button size="sm" variant="outline" onClick={() => handleBarcodeLookup(undefined, true)} disabled={busy || barcodeBusy} title="Bypass local cache and re-run live internet discovery">
                <RefreshCw className={`h-3.5 w-3.5 ${barcodeBusy ? 'animate-spin' : ''}`} />
              </Button>
            )}
          </div>

          {barcodeStages.length > 0 && (
            <div className="rounded-lg border border-sky-500/30 bg-sky-500/5 p-2.5 text-[11px] space-y-1">
              <div className="flex items-center justify-between font-semibold text-sky-300">
                <span>Real-Time Barcode Discovery Stages</span>
                {barcodeResult?.processing_time_ms !== undefined && !barcodeBusy && (
                  <span className="font-mono-tech">{barcodeResult.processing_time_ms} ms</span>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {barcodeStages.map((st, idx) => (
                  <Badge key={`${st.step}-${idx}`} tone={st.status === 'error' ? 'danger' : st.status === 'warning' ? 'warning' : 'info'}>
                    {st.message}
                  </Badge>
                ))}
              </div>
              {barcodeResult?.search_telemetry && barcodeResult.search_telemetry.configured === false && (
                <div className="text-rose-300 pt-1">
                  {barcodeResult.search_telemetry.configuration_error}
                </div>
              )}
            </div>
          )}

          {scanResult?.barcode_recovery && (
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-2.5 text-xs">
              {scanResult.barcode_recovery.detected ? (
                <div className="flex items-center justify-between text-emerald-400">
                  <span>
                    ✓ Barcode decoded ({scanResult.barcode_recovery.recovery_method}, {scanResult.barcode_recovery.agreement_count} pass agreement)
                  </span>
                  <span className="font-mono-tech font-bold">{scanResult.barcode_recovery.barcode}</span>
                </div>
              ) : (
                <span className="text-[var(--text-secondary)]">
                  No barcode decoded across {scanResult.barcode_recovery.attempts} image attempts (OCR continues independently).
                </span>
              )}
            </div>
          )}

          {barcodeResult && (
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3.5 text-xs space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono-tech text-sky-400">{barcodeResult.barcode} ({barcodeResult.barcode_format})</span>
                <Badge tone={barcodeResult.is_simulated ? 'warning' : barcodeResult.is_available ? 'info' : 'neutral'}>
                  {barcodeResult.source_name}
                </Badge>
              </div>
              {barcodeResult.product_name ? (
                <>
                  <div className="font-semibold text-sm">{barcodeResult.product_name}</div>
                  <div className="text-[var(--text-secondary)]">
                    {barcodeResult.brand} • {barcodeResult.category} • {barcodeResult.quantity || 'Qty via OCR'}
                  </div>
                  <div className="text-[11px] text-sky-300/90">
                    {barcodeResult.status_message || 'Retrieved from external database — never treated as physical label proof without OCR.'}
                  </div>
                </>
              ) : (
                <div className="text-amber-300">
                  {barcodeResult.status_message || barcodeResult.raw_payload?.message || 'Product unavailable in the barcode database. Activating OCR identification.'}
                </div>
              )}
            </div>
          )}

          {/* Alternative Search by Product Name / Brand (When Barcode Unavailable) */}
          <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
            <div className="text-xs font-semibold text-[var(--text-secondary)]">Search by Product Name / Brand (No Barcode Required)</div>
            <div className="flex gap-2">
              <Input
                value={nameSearchQuery}
                onChange={(e) => setNameSearchQuery(e.target.value)}
                placeholder="e.g. NutriGrain Biscuits or brand..."
                className="text-xs"
              />
              <Button size="sm" variant="secondary" onClick={handleSearchByProductName} disabled={busy}>
                <Search className="h-3.5 w-3.5" /> Search
              </Button>
            </div>
            {searchStatusMsg && <div className="text-[11px] text-[var(--text-secondary)]">{searchStatusMsg}</div>}
            {alternativeMatches.length > 0 && (
              <div className="max-h-44 overflow-y-auto space-y-1.5">
                {alternativeMatches.map((m, idx) => (
                  <div
                    key={idx}
                    className={`flex items-center justify-between gap-2 rounded-lg border p-2 text-xs ${
                      selectedMatch === m ? 'border-sky-400 bg-sky-500/10' : 'border-[var(--border-subtle)] bg-[var(--bg-secondary)]'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="font-semibold truncate">{m.product_name}</div>
                      <div className="text-[11px] text-[var(--text-secondary)] truncate">
                        {m.brand || 'Brand N/A'} • {m.quantity || 'Qty N/A'} • {m.source_name} ({Math.round((m.match_score || 0) * 100)}% match)
                      </div>
                    </div>
                    <Button size="sm" variant="outline" onClick={() => handleSelectAlternativeMatch(m)}>
                      {selectedMatch === m ? 'Selected' : 'Select'}
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {offlineSaved && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-300">
              <WifiOff className="h-4 w-4" /> Saved to IndexedDB offline draft queue.
            </div>
          )}

          {drafts.length > 0 && (
            <div className="space-y-2 pt-2 border-t border-[var(--border-subtle)]">
              <div className="text-xs font-semibold">Offline Drafts ({drafts.length})</div>
              {drafts.map((d) => (
                <div key={d.id} className="flex items-center justify-between rounded-lg bg-[var(--bg-secondary)] p-2.5 text-xs">
                  <span>{d.title}</span>
                  <Button size="sm" variant="secondary" onClick={() => handleSyncDraft(d)} disabled={!navigator.onLine || busy}>
                    <RefreshCw className="h-3 w-3" /> Sync
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Standalone Barcode-First Product Profile when scanned without image */}
      {!scanResult && barcodeResult?.profile && (
        <ProductProfilePanel
          key={`bc-${barcodeResult.barcode || 'none'}`}
          profile={barcodeResult.profile}
          searchTelemetry={barcodeResult.search_telemetry}
          processingTimeMs={barcodeResult.processing_time_ms}
          onCaptureLabel={() => extraUploadRef.current?.click()}
        />
      )}

      {/* AI Image Recovery Studio Output */}
      {scanResult && (
        <div className="space-y-6">
          {(barcodeResult?.profile || scanResult.product_profile) && (
            <ProductProfilePanel
              key={`scan-${scanResult.scan_id || selectedJob?.scan_id || 'cur'}`}
              profile={
                selectedMatch && barcodeResult?.profile
                  ? barcodeResult.profile
                  : profileOrigin === 'barcode' && barcodeResult?.profile
                    ? barcodeResult.profile
                    : (scanResult.product_profile || barcodeResult?.profile)
              }
              compliancePreview={scanResult.compliance_preview}
              searchTelemetry={barcodeResult?.search_telemetry}
              processingTimeMs={barcodeResult?.processing_time_ms}
              capturedImageUrl={scanResult.enhanced_image_url || scanResult.original_image_url}
              capturedSide={scanResult.side || capturedSide}
              onCaptureLabel={() => {
                setCapturedSide('back')
                extraUploadRef.current?.click()
              }}
            />
          )}
          {/* Action Toolbar */}
          <Card className="flex flex-wrap items-center justify-between gap-3 border-sky-500/30 bg-sky-500/5 p-4">
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => rerunFromStoredImage('smart')} disabled={busy}>
                <Wand2 className="h-3.5 w-3.5" /> Auto Enhance
              </Button>
              <Button size="sm" variant="secondary" onClick={() => rerunFromStoredImage('deep')} disabled={busy}>
                <Search className="h-3.5 w-3.5" /> Deep Scan
              </Button>
              <Button size="sm" variant="outline" onClick={() => rerunFromStoredImage(scanMode)} disabled={busy}>
                <RefreshCw className="h-3.5 w-3.5" /> Retry OCR
              </Button>
              <Button size="sm" variant="outline" onClick={handleBarcodeRecoverOnly} disabled={busy}>
                <ScanBarcode className="h-3.5 w-3.5" /> Retry Barcode
              </Button>
              <Button size="sm" variant="outline" onClick={handleSearchByProductName} disabled={busy}>
                <Search className="h-3.5 w-3.5" /> Search by Product Name
              </Button>
              <Button size="sm" variant={viewMode === 'compare' ? 'primary' : 'ghost'} onClick={() => setViewMode('compare')}>
                <Layers className="h-3.5 w-3.5" /> Compare Images
              </Button>
              <Button size="sm" variant={viewMode === 'original' ? 'primary' : 'ghost'} onClick={() => setViewMode('original')}>
                <Eye className="h-3.5 w-3.5" /> View Original
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setCapturedSide('back')
                  extraUploadRef.current?.click()
                }}
              >
                <PlusSquare className="h-3.5 w-3.5" /> Capture Additional Image
              </Button>
              <input
                ref={extraUploadRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) runRecoveryPipeline(f)
                  e.target.value = ''
                }}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" onClick={() => setShowTechnicalDetails((v) => !v)}>
                <Eye className="h-3.5 w-3.5" /> {showTechnicalDetails ? 'Hide Technical Details' : 'View Technical Details'}
              </Button>
              <Button size="sm" variant="outline" onClick={handleGenerateDirectReport} disabled={busy}>
                <FileText className="h-3.5 w-3.5" /> Generate Report
              </Button>
              <Button size="sm" onClick={handleContinueInvestigation} disabled={busy}>
                Continue Investigation <ArrowRight className="h-4 w-4" />
              </Button>
            </div>
          </Card>

          {showTechnicalDetails && (
            <div className="space-y-4">

          {/* Context-Specific Pipeline Status Messages */}
          {(scanResult.status_messages || []).length > 0 && (
            <div className="flex flex-wrap gap-2">
              {scanResult.status_messages.map((sm: string, idx: number) => (
                <Badge key={idx} tone="info">{sm}</Badge>
              ))}
            </div>
          )}

          {/* Metrics Row */}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
            <Card className="p-3.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Original Quality</div>
              <div className="mt-1 font-mono-tech text-xl font-bold text-amber-400">
                {scanResult.original_quality?.quality_score ?? 0}/100
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                {scanResult.original_quality?.width}×{scanResult.original_quality?.height}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Enhanced Quality</div>
              <div className="mt-1 font-mono-tech text-xl font-bold text-emerald-400">
                {scanResult.enhanced_quality?.quality_score ?? 0}/100
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                Blur: {scanResult.enhanced_quality?.blur_score ?? 0}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] text-[var(--text-secondary)]">OCR Confidence</div>
              <div className="mt-1 font-mono-tech text-xl font-bold text-sky-400">
                {Math.round((scanResult.average_confidence || 0) * 100)}%
              </div>
              <div className="text-[11px] text-[var(--text-secondary)]">{scanResult.engine}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Extracted Fields</div>
              <div className="mt-1 font-mono-tech text-xl font-bold text-indigo-400">{detectedCount}</div>
              <div className="text-[11px] text-[var(--text-secondary)]">
                {scanResult.pass_summaries?.length || 1} OCR pass(es)
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] text-[var(--text-secondary)]">Processing Time</div>
              <div className="mt-1 font-mono-tech text-xl font-bold">{scanResult.processing_time_ms} ms</div>
              <div className="text-[11px] text-[var(--text-secondary)]">Mode: {scanResult.mode?.toUpperCase()}</div>
            </Card>
          </div>

          {/* Interactive Before/After Comparison Slider + Zoom/Pan + Bounding Boxes */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-7 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-display text-sm font-bold">
                  {viewMode === 'compare'
                    ? 'Interactive Before / After Recovery Comparison'
                    : viewMode === 'original'
                      ? 'Original Captured Evidence'
                      : 'Enhanced Recovery View'}
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <button type="button" onClick={() => setShowBoxes((v) => !v)} className="text-sky-400 hover:underline cursor-pointer">
                    {showBoxes ? 'Hide Boxes' : 'Show Boxes'}
                  </button>
                  <button type="button" onClick={() => setZoom((z) => Math.max(1, Number((z - 0.25).toFixed(2))))} className="rounded border border-[var(--border-subtle)] p-1 cursor-pointer" aria-label="Zoom out">
                    <ZoomOut className="h-3.5 w-3.5" />
                  </button>
                  <span className="font-mono-tech">{zoom}x</span>
                  <button type="button" onClick={() => setZoom((z) => Math.min(3, Number((z + 0.25).toFixed(2))))} className="rounded border border-[var(--border-subtle)] p-1 cursor-pointer" aria-label="Zoom in">
                    <ZoomIn className="h-3.5 w-3.5" />
                  </button>
                  {zoom > 1 && (
                    <button
                      type="button"
                      onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }) }}
                      className="rounded border border-[var(--border-subtle)] px-2 py-0.5 cursor-pointer"
                    >
                      <Move className="inline h-3 w-3 mr-1" /> Reset
                    </button>
                  )}
                </div>
              </div>

              {viewMode === 'compare' && (
                <div className="flex items-center gap-3 text-xs">
                  <span className="font-mono-tech text-amber-400">Original</span>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={sliderPct}
                    onChange={(e) => setSliderPct(Number(e.target.value))}
                    className="flex-1 accent-sky-400 cursor-pointer"
                    aria-label="Before and after comparison slider"
                  />
                  <span className="font-mono-tech text-emerald-400">Enhanced</span>
                </div>
              )}

              <div
                className="relative h-[380px] w-full overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-slate-950 select-none"
                onMouseMove={(e) => {
                  if (zoom > 1 && e.buttons === 1) {
                    setPan((p) => ({ x: p.x + e.movementX, y: p.y + e.movementY }))
                  }
                }}
              >
                <div
                  style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, transformOrigin: 'center center' }}
                  className="relative h-full w-full transition-transform duration-75"
                >
                  {/* Base Enhanced (or Original if viewMode === 'original') */}
                  <img
                    src={resolveApiUrl(viewMode === 'original' ? scanResult.original_image_url : scanResult.enhanced_image_url)}
                    alt="Recovered label"
                    className="h-full w-full object-contain"
                    draggable={false}
                  />

                  {/* Clipped Original Overlay in Compare Mode */}
                  {viewMode === 'compare' && (
                    <div
                      style={{ clipPath: `inset(0 ${100 - sliderPct}% 0 0)` }}
                      className="absolute inset-0"
                    >
                      <img
                        src={resolveApiUrl(scanResult.original_image_url)}
                        alt="Original label"
                        className="h-full w-full object-contain"
                        draggable={false}
                      />
                    </div>
                  )}

                  {viewMode === 'compare' && (
                    <div
                      style={{ left: `${sliderPct}%` }}
                      className="pointer-events-none absolute inset-y-0 w-0.5 bg-sky-400 shadow-[0_0_8px_#38BDF8]"
                    />
                  )}

                  {/* Detected OCR Text Bounding Boxes */}
                  {showBoxes &&
                    (scanResult.regions || []).slice(0, 18).map((reg: any, idx: number) =>
                      reg.bbox && reg.bbox.length === 4 ? (
                        <div
                          key={idx}
                          title={`${reg.text} (${Math.round((reg.confidence || 0) * 100)}%)`}
                          style={{
                            left: `${reg.bbox[0] * 100}%`,
                            top: `${reg.bbox[1] * 100}%`,
                            width: `${reg.bbox[2] * 100}%`,
                            height: `${reg.bbox[3] * 100}%`,
                          }}
                          className="pointer-events-none absolute border border-sky-400/75 bg-sky-400/10"
                        />
                      ) : null,
                    )}
                </div>
              </div>
            </Card>

            {/* Applied Enhancements, Warnings & Pass Telemetry */}
            <Card className="lg:col-span-5 space-y-4">
              <div className="space-y-2">
                <div className="font-display text-sm font-bold">Applied Enhancement Operations</div>
                <div className="flex flex-wrap gap-1.5">
                  {(scanResult.applied_enhancements || []).length > 0 ? (
                    scanResult.applied_enhancements.map((op: string) => (
                      <Badge key={op} tone="info">{op.replace(/_/g, ' ')}</Badge>
                    ))
                  ) : (
                    <Badge tone="neutral">No heavy distortion detected</Badge>
                  )}
                </div>
              </div>

              {(scanResult.warnings || []).length > 0 && (
                <div className="space-y-1.5 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs">
                  <div className="font-semibold text-amber-300">Diagnostic Findings & Guidance</div>
                  {scanResult.warnings.map((w: string, idx: number) => (
                    <div key={idx} className="text-amber-200/90">• {w}</div>
                  ))}
                </div>
              )}

              {scanResult.classification && (
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-[var(--text-secondary)]">Predicted Category</span>
                    <Badge tone="info">{Math.round((scanResult.classification.confidence || 0) * 100)}%</Badge>
                  </div>
                  <div className="font-display text-base font-bold">{scanResult.classification.predicted_category}</div>
                </div>
              )}

              <div className="space-y-1.5">
                <div className="font-display text-xs font-bold text-[var(--text-secondary)]">Multi-Pass OCR Telemetry</div>
                <div className="max-h-36 overflow-y-auto space-y-1 font-mono-tech text-[11px]">
                  {(scanResult.pass_summaries || []).map((ps: any, idx: number) => (
                    <div key={idx} className="flex justify-between rounded bg-[var(--bg-secondary)] px-2.5 py-1">
                      <span className="text-sky-400">{ps.pass_name}</span>
                      <span>{ps.lines_detected} lines • {ps.fields_extracted} fields • {Math.round((ps.average_confidence || 0) * 100)}%</span>
                    </div>
                  ))}
                </div>
              </div>
            </Card>
          </div>

          {/* Field-Level Confidence & Provenance Table */}
          <Card className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-bold">Field-Level Confidence & Verification Provenance</h2>
                <p className="text-xs text-[var(--text-secondary)]">
                  Distinguishes original detections, enhancement-recovered values, low-confidence conflicts, and external database records.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowAllFields((v) => !v)}
                className="text-xs text-sky-400 hover:underline cursor-pointer"
              >
                {showAllFields ? 'Hide Undetected Fields' : 'Show All 22 Schema Fields'}
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <tr>
                    <th className="py-2 pr-4">Field</th>
                    <th className="py-2 pr-4">Extracted Value</th>
                    <th className="py-2 pr-4">Source</th>
                    <th className="py-2 pr-4">OCR Conf.</th>
                    <th className="py-2 pr-4">Verification Status</th>
                    <th className="py-2">Alternatives / Conflicts</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {fieldRows.map((row) => (
                    <tr key={row.field_key} className="hover:bg-slate-800/20">
                      <td className="py-2.5 pr-4 font-medium">{row.field_label}</td>
                      <td className="py-2.5 pr-4 font-mono-tech">
                        {row.value || <span className="text-slate-500">—</span>}
                      </td>
                      <td className="py-2.5 pr-4 text-[var(--text-secondary)]">{row.source}</td>
                      <td className="py-2.5 pr-4 font-mono-tech">
                        {row.confidence > 0 ? `${Math.round(row.confidence * 100)}%` : '—'}
                      </td>
                      <td className="py-2.5 pr-4">
                        <Badge tone={verificationTone(row.verification_status)}>{row.verification_status}</Badge>
                      </td>
                      <td className="py-2.5 text-[11px] text-amber-300">
                        {row.conflict_detected && row.alternatives?.length > 0
                          ? row.alternatives.map((a: any) => `${a.value} (${Math.round(a.confidence * 100)}%)`).join(' | ')
                          : <CheckCircle2 className="inline h-3.5 w-3.5 text-emerald-500/60" />}
                      </td>
                    </tr>
                  ))}
                  {(scanResult.external_reference || []).map((ext: any) => (
                    <tr key={`ext-${ext.field_key}`} className="bg-indigo-500/5">
                      <td className="py-2.5 pr-4 font-medium">{ext.field_label} (DB Ref)</td>
                      <td className="py-2.5 pr-4 font-mono-tech">{ext.value}</td>
                      <td className="py-2.5 pr-4 text-indigo-300">{ext.source}</td>
                      <td className="py-2.5 pr-4 font-mono-tech">—</td>
                      <td className="py-2.5 pr-4">
                        <Badge tone="neutral">{ext.verification_status}</Badge>
                      </td>
                      <td className="py-2.5 text-[11px] text-[var(--text-secondary)]">External reference only</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
