import { openDB, type DBSchema } from 'idb'

export interface OfflineDraft {
  id: string
  title: string
  barcode: string
  packageShape: string
  notes: string
  images: Array<{
    side: string
    filename: string
    dataUrl: string
    capturedAt: string
  }>
  createdAt: string
  synced: boolean
}

interface NiyamDB extends DBSchema {
  drafts: {
    key: string
    value: OfflineDraft
  }
  lookupCache: {
    key: string
    value: { barcode: string; payload: any; cachedAt: string }
  }
}

const dbPromise = openDB<NiyamDB>('niyam360-offline-db', 1, {
  upgrade(db) {
    if (!db.objectStoreNames.contains('drafts')) {
      db.createObjectStore('drafts', { keyPath: 'id' })
    }
    if (!db.objectStoreNames.contains('lookupCache')) {
      db.createObjectStore('lookupCache', { keyPath: 'barcode' })
    }
  },
})

export async function saveOfflineDraft(draft: OfflineDraft): Promise<void> {
  const db = await dbPromise
  await db.put('drafts', draft)
}

export async function getOfflineDrafts(): Promise<OfflineDraft[]> {
  const db = await dbPromise
  const all = await db.getAll('drafts')
  return all.sort((a, b) => b.createdAt.localeCompare(a.createdAt))
}

export async function deleteOfflineDraft(id: string): Promise<void> {
  const db = await dbPromise
  await db.delete('drafts', id)
}

export async function cacheBarcodeLookup(barcode: string, payload: any): Promise<void> {
  const db = await dbPromise
  await db.put('lookupCache', { barcode, payload, cachedAt: new Date().toISOString() })
}

export async function getCachedBarcodeLookup(barcode: string): Promise<any | null> {
  const db = await dbPromise
  const rec = await db.get('lookupCache', barcode)
  return rec ? rec.payload : null
}

/**
 * Compress high-resolution mobile photos gently (preserving >=1400px longest side and 0.90 JPEG quality)
 * so OCR label readability is preserved while reducing upload bandwidth.
 */
export async function compressImagePreservingReadability(file: File): Promise<File> {
  if (file.size < 900 * 1024) return file
  return new Promise((resolve) => {
    const img = new Image()
    const url = URL.createObjectURL(file)
    img.onload = () => {
      URL.revokeObjectURL(url)
      const maxDim = 1600
      let { width, height } = img
      if (Math.max(width, height) > maxDim) {
        const scale = maxDim / Math.max(width, height)
        width = Math.round(width * scale)
        height = Math.round(height * scale)
      }
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        resolve(file)
        return
      }
      ctx.drawImage(img, 0, 0, width, height)
      canvas.toBlob(
        (blob) => {
          if (!blob) {
            resolve(file)
            return
          }
          resolve(new File([blob], file.name.replace(/\.\w+$/, '.jpg'), { type: 'image/jpeg' }))
        },
        'image/jpeg',
        0.9,
      )
    }
    img.onerror = () => {
      URL.revokeObjectURL(url)
      resolve(file)
    }
    img.src = url
  })
}
