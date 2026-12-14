import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Html, OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import { resolveApiUrl } from '@/lib/api'

export interface TwinAnnotation {
  id: string
  field_key: string
  label: string
  value: string | null
  side: string
  status: 'passed' | 'potential_violation' | 'needs_review' | 'not_captured'
  rule_code?: string
  confidence?: number
  explanation?: string
  suggested_correction?: string
}

interface ProductDigitalTwin3DProps {
  shape: 'box' | 'bottle' | 'can' | 'pouch' | 'packet'
  images: Array<{ side: string; url: string }>
  annotations: TwinAnnotation[]
  selectedId: string | null
  onSelectAnnotation: (ann: TwinAnnotation) => void
  force2D?: boolean
}

const STATUS_HEX: Record<TwinAnnotation['status'], string> = {
  passed: '#22C55E',
  potential_violation: '#EF4444',
  needs_review: '#F59E0B',
  not_captured: '#64748B',
}

function getPinPosition(side: string, index: number): [number, number, number] {
  const offset = ((index % 3) - 1) * 0.55
  switch (side.toLowerCase()) {
    case 'front':
      return [offset, 0.5 - (index % 2) * 0.7, 0.62]
    case 'back':
    case 'rear':
      return [offset, 0.45 - (index % 2) * 0.65, -0.62]
    case 'left':
      return [-1.08, offset, 0]
    case 'right':
      return [1.08, offset, 0]
    case 'top':
      return [offset, 1.35, 0]
    default:
      return [offset, -1.1, 0.3]
  }
}

const FACE_ROTATIONS: Record<string, [number, number]> = {
  front: [0, 0],
  back: [0, Math.PI],
  left: [0, Math.PI / 2],
  right: [0, -Math.PI / 2],
  top: [Math.PI / 2, 0],
  bottom: [-Math.PI / 2, 0],
}

const TwinMesh: React.FC<{
  shape: string
  images: Array<{ side: string; url: string }>
  annotations: TwinAnnotation[]
  selectedId: string | null
  focusedFace: string | null
  onSelectAnnotation: (a: TwinAnnotation) => void
}> = ({ shape, images, annotations, selectedId, focusedFace, onSelectAnnotation }) => {
  const groupRef = useRef<THREE.Group>(null)
  const [textures, setTextures] = useState<Record<string, THREE.Texture>>({})

  useEffect(() => {
    const loader = new THREE.TextureLoader()
    loader.setCrossOrigin('anonymous')
    let active = true
    images.forEach((im) => {
      loader.load(
        resolveApiUrl(im.url),
        (tex) => {
          if (active) {
            setTextures((prev) => ({ ...prev, [im.side.toLowerCase()]: tex }))
          }
        },
        undefined,
        () => {},
      )
    })
    return () => {
      active = false
    }
  }, [images])

  useEffect(() => {
    if (groupRef.current && focusedFace && FACE_ROTATIONS[focusedFace]) {
      const [rx, ry] = FACE_ROTATIONS[focusedFace]
      groupRef.current.rotation.set(rx, ry, 0)
    }
  }, [focusedFace])

  useFrame((_, delta) => {
    if (groupRef.current && !selectedId && !focusedFace) {
      groupRef.current.rotation.y += delta * 0.08
    }
  })

  const frontTex = textures.front || null
  const backTex = textures.back || null
  const leftTex = textures.left || null
  const rightTex = textures.right || null

  const defaultMatProps = useMemo(() => ({ color: '#1E293B', roughness: 0.45, metalness: 0.15 }), [])

  return (
    <group ref={groupRef}>
      {shape === 'bottle' || shape === 'can' ? (
        <group>
          <mesh>
            <cylinderGeometry args={[0.85, 0.85, shape === 'can' ? 2.2 : 2.4, 36]} />
            <meshStandardMaterial map={frontTex || backTex} color={frontTex ? '#ffffff' : '#1E293B'} roughness={0.35} />
          </mesh>
          {shape === 'bottle' && (
            <mesh position={[0, 1.45, 0]}>
              <cylinderGeometry args={[0.32, 0.42, 0.55, 24]} />
              <meshStandardMaterial color="#38BDF8" roughness={0.3} metalness={0.3} />
            </mesh>
          )}
        </group>
      ) : (
        <mesh>
          <boxGeometry args={shape === 'pouch' || shape === 'packet' ? [1.9, 2.5, 0.55] : [1.9, 2.4, 1.1]} />
          <meshStandardMaterial attach="material-0" map={rightTex} color={rightTex ? '#ffffff' : defaultMatProps.color} roughness={0.4} />
          <meshStandardMaterial attach="material-1" map={leftTex} color={leftTex ? '#ffffff' : defaultMatProps.color} roughness={0.4} />
          <meshStandardMaterial attach="material-2" color="#0F172A" roughness={0.5} />
          <meshStandardMaterial attach="material-3" color="#0F172A" roughness={0.5} />
          <meshStandardMaterial attach="material-4" map={frontTex} color={frontTex ? '#ffffff' : defaultMatProps.color} roughness={0.35} />
          <meshStandardMaterial attach="material-5" map={backTex} color={backTex ? '#ffffff' : defaultMatProps.color} roughness={0.35} />
        </mesh>
      )}

      {annotations.map((ann, idx) => {
        const pos = getPinPosition(ann.side, idx)
        const hex = STATUS_HEX[ann.status]
        const isSelected = selectedId === ann.id
        return (
          <group key={ann.id} position={pos}>
            <mesh onClick={() => onSelectAnnotation(ann)}>
              <sphereGeometry args={[isSelected ? 0.11 : 0.08, 16, 16]} />
              <meshBasicMaterial color={hex} />
            </mesh>
            <Html distanceFactor={8} position={[0.12, 0.08, 0]}>
              <button
                type="button"
                onClick={() => onSelectAnnotation(ann)}
                style={{ borderColor: hex }}
                className={`cursor-pointer rounded-md border bg-slate-950/90 px-2 py-0.5 text-[10px] font-mono-tech text-slate-100 shadow transition whitespace-nowrap ${
                  isSelected ? 'ring-2 ring-sky-400 scale-105' : 'opacity-90 hover:opacity-100'
                }`}
              >
                {ann.label}
              </button>
            </Html>
          </group>
        )
      })}
    </group>
  )
}

export const ProductDigitalTwin3D: React.FC<ProductDigitalTwin3DProps> = ({
  shape,
  images,
  annotations,
  selectedId,
  onSelectAnnotation,
  force2D = false,
}) => {
  const [use2D, setUse2D] = useState(force2D)
  const [focusedFace, setFocusedFace] = useState<string | null>('front')

  if (use2D) {
    const sides = ['front', 'back', 'left', 'right', 'top', 'bottom']
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <span className="text-xs text-slate-400">2D Package-View Fallback (6 Faces)</span>
          <button
            type="button"
            onClick={() => setUse2D(false)}
            className="rounded border border-sky-500/40 px-2.5 py-1 text-xs text-sky-400 hover:bg-sky-500/10 cursor-pointer"
          >
            Switch to 3D Twin
          </button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {sides.map((side) => {
            const img = images.find((i) => i.side.toLowerCase() === side)
            const sideAnns = annotations.filter((a) => a.side.toLowerCase() === side)
            return (
              <div key={side} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] p-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="font-mono-tech text-xs uppercase text-sky-400">{side} view</span>
                  <span className="text-[11px] text-slate-400">{img ? 'Captured' : 'Not Captured'}</span>
                </div>
                {img ? (
                  <img src={resolveApiUrl(img.url)} alt={`${side} label`} className="mb-2 h-32 w-full rounded object-cover" />
                ) : (
                  <div className="mb-2 flex h-32 items-center justify-center rounded border border-dashed border-slate-700 text-xs text-slate-500">
                    No image captured
                  </div>
                )}
                <div className="flex flex-wrap gap-1.5">
                  {sideAnns.map((a) => (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() => onSelectAnnotation(a)}
                      style={{ borderColor: STATUS_HEX[a.status] }}
                      className="rounded border px-2 py-0.5 text-[11px] font-mono-tech hover:bg-slate-800 cursor-pointer"
                    >
                      {a.label}
                    </button>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      </div>
    )
  }

  return (
    <div className="relative h-[440px] w-full overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[#070B14]">
      <div className="absolute top-3 left-3 z-10 flex flex-wrap items-center gap-1.5">
        {(['front', 'back', 'left', 'right', 'top', 'bottom'] as const).map((face) => (
          <button
            key={face}
            type="button"
            onClick={() => setFocusedFace(face)}
            className={`rounded border px-2 py-1 text-[11px] font-mono-tech uppercase cursor-pointer ${
              focusedFace === face
                ? 'border-sky-400 bg-sky-500/20 text-sky-300'
                : 'border-slate-700 bg-slate-950/80 text-slate-300 hover:border-sky-400/50'
            }`}
          >
            {face}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setFocusedFace(null)}
          className={`rounded border px-2 py-1 text-[11px] font-mono-tech cursor-pointer ${
            focusedFace === null
              ? 'border-sky-400 bg-sky-500/20 text-sky-300'
              : 'border-slate-700 bg-slate-950/80 text-slate-300'
          }`}
        >
          Auto
        </button>
      </div>
      <button
        type="button"
        onClick={() => setUse2D(true)}
        className="absolute top-3 right-3 z-10 rounded-md border border-slate-700 bg-slate-950/80 px-2.5 py-1 text-xs text-slate-300 hover:border-sky-400 cursor-pointer"
      >
        2D Package View
      </button>
      <Canvas camera={{ position: [2.6, 1.4, 4.2], fov: 44 }} dpr={[1, 1.5]}>
        <ambientLight intensity={0.9} />
        <directionalLight position={[5, 5, 5]} intensity={1.2} />
        <directionalLight position={[-5, -3, -4]} intensity={0.5} color="#38BDF8" />
        <TwinMesh
          shape={shape}
          images={images}
          annotations={annotations}
          selectedId={selectedId}
          focusedFace={focusedFace}
          onSelectAnnotation={onSelectAnnotation}
        />
        <OrbitControls enableDamping />
      </Canvas>
    </div>
  )
}
