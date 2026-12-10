import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Html, OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import { ShieldCheck, ScanLine, Fingerprint } from 'lucide-react'

function createLabelTexture(side: 'front' | 'back') {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 680
  const ctx = canvas.getContext('2d')!

  ctx.fillStyle = '#0D1424'
  ctx.fillRect(0, 0, 512, 680)

  // Border
  ctx.strokeStyle = '#38BDF8'
  ctx.lineWidth = 4
  ctx.strokeRect(16, 16, 480, 648)

  if (side === 'front') {
    ctx.fillStyle = '#111B2E'
    ctx.fillRect(32, 36, 448, 92)
    ctx.fillStyle = '#38BDF8'
    ctx.font = 'bold 28px sans-serif'
    ctx.fillText('NUTRIGRAIN CLASSIC', 52, 82)
    ctx.fillStyle = '#94A3B8'
    ctx.font = '18px monospace'
    ctx.fillText('WHOLE WHEAT DIGESTIVE BISCUITS', 52, 112)

    // OCR Detection Boxes
    ctx.strokeStyle = '#22C55E'
    ctx.lineWidth = 3
    ctx.strokeRect(48, 170, 416, 95)
    ctx.fillStyle = '#22C55E'
    ctx.font = 'bold 14px monospace'
    ctx.fillText('OCR REGION #1 • 98% CONF', 56, 162)
    ctx.fillStyle = '#F8FAFC'
    ctx.font = 'bold 26px sans-serif'
    ctx.fillText('NET QTY: 200 g', 68, 224)

    ctx.strokeStyle = '#6366F1'
    ctx.strokeRect(48, 305, 416, 110)
    ctx.fillStyle = '#818CF8'
    ctx.font = 'bold 14px monospace'
    ctx.fillText('OCR REGION #2 • VERIFIED', 56, 297)
    ctx.fillStyle = '#F8FAFC'
    ctx.font = 'bold 24px sans-serif'
    ctx.fillText('MRP: ₹50.00 (Incl. of all taxes)', 66, 355)
    ctx.fillStyle = '#94A3B8'
    ctx.font = '18px monospace'
    ctx.fillText('USP: ₹0.25 / g', 66, 392)

    // Digital Fingerprint block
    ctx.fillStyle = '#0F172A'
    ctx.fillRect(48, 450, 416, 70)
    ctx.strokeStyle = '#38BDF8'
    ctx.lineWidth = 1.5
    ctx.strokeRect(48, 450, 416, 70)
    ctx.fillStyle = '#38BDF8'
    ctx.font = '13px monospace'
    ctx.fillText('DIGITAL FINGERPRINT: 9f4c82b1e7d0', 64, 480)
    ctx.fillStyle = '#22C55E'
    ctx.fillText('RULE 6(1)(a)-(e): EVALUATED PASS', 64, 505)

    // Animated Barcode representation
    ctx.fillStyle = '#F8FAFC'
    ctx.fillRect(96, 545, 320, 88)
    ctx.fillStyle = '#070B14'
    for (let x = 115; x < 395; x += 6) {
      const w = (x * 7) % 4 === 0 ? 4 : 2
      ctx.fillRect(x, 556, w, 52)
    }
    ctx.font = 'bold 15px monospace'
    ctx.fillText('8 901058 851236', 175, 625)
  } else {
    ctx.fillStyle = '#38BDF8'
    ctx.font = 'bold 22px monospace'
    ctx.fillText('REAR REGULATORY PANEL', 46, 74)
    const rows = [
      'MFD: 08/2026   BEST BEFORE: 08/2027',
      'BATCH NO: NG2608B',
      'MFD BY: NutriGrain Foods Pvt Ltd',
      'MIDC Pune, Maharashtra - 411019',
      'CARE: 1800-123-4567',
      'EMAIL: care@nutrigrain.example',
      'FSSAI LIC: 10012022000123',
      'ORIGIN: INDIA',
    ]
    ctx.fillStyle = '#E2E8F0'
    ctx.font = '17px monospace'
    rows.forEach((r, idx) => {
      ctx.fillText(r, 46, 130 + idx * 52)
    })
  }

  const tex = new THREE.CanvasTexture(canvas)
  tex.anisotropy = 4
  return tex
}

const RotatingPackage: React.FC<{ pointer: { x: number; y: number } }> = ({ pointer }) => {
  const groupRef = useRef<THREE.Group>(null)
  const scanLineRef = useRef<THREE.Mesh>(null)

  const frontTex = useMemo(() => createLabelTexture('front'), [])
  const backTex = useMemo(() => createLabelTexture('back'), [])

  useFrame((state, delta) => {
    if (groupRef.current) {
      groupRef.current.rotation.y += delta * 0.35
      groupRef.current.rotation.x = THREE.MathUtils.lerp(groupRef.current.rotation.x, pointer.y * 0.25, 0.08)
    }
    if (scanLineRef.current) {
      scanLineRef.current.position.y = Math.sin(state.clock.elapsedTime * 1.9) * 1.45
    }
  })

  return (
    <group ref={groupRef}>
      <mesh castShadow>
        <boxGeometry args={[2.1, 2.8, 0.9]} />
        <meshStandardMaterial attach="material-0" color="#111B2E" roughness={0.4} metalness={0.2} />
        <meshStandardMaterial attach="material-1" color="#111B2E" roughness={0.4} metalness={0.2} />
        <meshStandardMaterial attach="material-2" color="#1E293B" roughness={0.4} metalness={0.2} />
        <meshStandardMaterial attach="material-3" color="#1E293B" roughness={0.4} metalness={0.2} />
        <meshStandardMaterial attach="material-4" map={frontTex} roughness={0.35} metalness={0.1} />
        <meshStandardMaterial attach="material-5" map={backTex} roughness={0.35} metalness={0.1} />
      </mesh>

      {/* Laser Scan Plane */}
      <mesh ref={scanLineRef} position={[0, 0, 0.48]}>
        <planeGeometry args={[2.25, 0.05]} />
        <meshBasicMaterial color="#38BDF8" transparent opacity={0.85} />
      </mesh>

      {/* Compliance Floating Tag */}
      <Html position={[1.25, 1.05, 0.3]} center distanceFactor={7}>
        <div className="pointer-events-none rounded-lg border border-emerald-500/40 bg-slate-950/90 px-2.5 py-1 text-[11px] font-mono-tech text-emerald-400 shadow-lg whitespace-nowrap">
          ✓ Rule 6(1)(e) MRP Verified
        </div>
      </Html>
      <Html position={[-1.25, -0.5, 0.3]} center distanceFactor={7}>
        <div className="pointer-events-none rounded-lg border border-sky-500/40 bg-slate-950/90 px-2.5 py-1 text-[11px] font-mono-tech text-sky-400 shadow-lg whitespace-nowrap">
          OCR Region • 98% Conf
        </div>
      </Html>
    </group>
  )
}

export const Hero3DPackage: React.FC<{ reducedMotion?: boolean }> = ({ reducedMotion = false }) => {
  const [pointer, setPointer] = useState({ x: 0, y: 0 })
  const [webglOk, setWebglOk] = useState(true)

  useEffect(() => {
    try {
      const c = document.createElement('canvas')
      const gl = c.getContext('webgl') || c.getContext('webgl2')
      if (!gl) setWebglOk(false)
    } catch {
      setWebglOk(false)
    }
  }, [])

  if (!webglOk || reducedMotion) {
    return (
      <div className="relative flex h-[380px] w-full flex-col justify-between rounded-2xl border border-sky-500/30 bg-[#0D1424] p-6 shadow-xl">
        <div className="flex items-center justify-between">
          <span className="font-mono-tech text-xs text-sky-400">2D INTERACTIVE PREVIEW</span>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs text-emerald-400">
            <ShieldCheck className="h-3.5 w-3.5" /> Evaluated Checks Ready
          </span>
        </div>
        <div className="space-y-3 rounded-xl border border-slate-700/60 bg-[#111B2E] p-4">
          <div className="flex items-center justify-between">
            <span className="font-display text-lg font-bold">NutriGrain Digestive Biscuits</span>
            <ScanLine className="h-5 w-5 text-sky-400" />
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs font-mono-tech">
            <div className="rounded bg-slate-900/70 p-2 text-emerald-400">MRP: ₹50.00 ✓</div>
            <div className="rounded bg-slate-900/70 p-2 text-emerald-400">Net Qty: 200 g ✓</div>
            <div className="rounded bg-slate-900/70 p-2 text-sky-400">Barcode: 8901058851236</div>
            <div className="rounded bg-slate-900/70 p-2 text-indigo-400">USP: ₹0.25/g</div>
          </div>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-400 font-mono-tech">
          <Fingerprint className="h-4 w-4 text-sky-400" /> Digital Fingerprint: 9f4c82b1e7d0
        </div>
      </div>
    )
  }

  return (
    <div
      className="relative h-[400px] w-full rounded-2xl border border-sky-500/20 bg-gradient-to-b from-[#0D1424] to-[#070B14]"
      onMouseMove={(e) => {
        const rect = e.currentTarget.getBoundingClientRect()
        const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1
        const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1
        setPointer({ x: nx, y: ny })
      }}
    >
      <div className="pointer-events-none absolute top-3 left-4 z-10 flex items-center gap-2 rounded-full border border-sky-500/30 bg-slate-950/70 px-3 py-1 text-[11px] font-mono-tech text-sky-300">
        <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" />
        Interactive 3D Package Twin • Drag to Rotate
      </div>
      <Canvas camera={{ position: [0, 0.2, 4.7], fov: 42 }} dpr={[1, 1.5]}>
        <ambientLight intensity={0.8} />
        <directionalLight position={[4, 5, 5]} intensity={1.3} />
        <pointLight position={[-4, -2, 3]} intensity={0.6} color="#38BDF8" />
        <RotatingPackage pointer={pointer} />
        <OrbitControls enableZoom={false} enablePan={false} />
      </Canvas>
    </div>
  )
}
