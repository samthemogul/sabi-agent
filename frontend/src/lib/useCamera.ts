import { useCallback, useEffect, useRef, useState } from 'react'

export type Facing = 'environment' | 'user'

/**
 * The user's camera for "show Sabi". Frames are captured only when sent with a message (or by
 * the agent's look_at_camera tool); nothing is recorded or stored.
 */
export function useCamera() {
  const [on, setOn] = useState(false)
  const [facing, setFacing] = useState<Facing>('environment')
  const [error, setError] = useState<string | null>(null)
  const [canFlip, setCanFlip] = useState(false)
  const stream = useRef<MediaStream | null>(null)
  const video = useRef<HTMLVideoElement | null>(null)

  const stopTracks = () => {
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
  }

  const open = useCallback(async (want: Facing): Promise<boolean> => {
    setError(null)
    stopTracks()
    try {
      const s = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: want }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      })
      stream.current = s
      if (video.current) video.current.srcObject = s
      setFacing(want)
      setOn(true)
      const cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'videoinput')
      setCanFlip(cams.length > 1)
      return true
    } catch (e) {
      setOn(false)
      const name = (e as Error).name
      setError(name === 'NotAllowedError' ? 'Allow camera access to show Sabi things.' : name === 'NotFoundError' ? 'No camera found on this device.' : 'Couldn’t open the camera.')
      return false
    }
  }, [])

  const start = useCallback(() => open(facing), [open, facing])
  const stop = useCallback(() => {
    stopTracks()
    setOn(false)
  }, [])
  const flip = useCallback(() => open(facing === 'environment' ? 'user' : 'environment'), [open, facing])

  /** Attach the live stream to a <video> element (callback ref). */
  const attach = useCallback((el: HTMLVideoElement | null) => {
    video.current = el
    if (el && stream.current) el.srcObject = stream.current
  }, [])

  /** Grab the current frame as a JPEG (longest side `max` px). */
  const capture = useCallback(async (max = 768, quality = 0.7): Promise<Blob | null> => {
    const v = video.current
    if (!v || !stream.current || !v.videoWidth) return null
    const scale = Math.min(1, max / Math.max(v.videoWidth, v.videoHeight))
    const c = document.createElement('canvas')
    c.width = Math.round(v.videoWidth * scale)
    c.height = Math.round(v.videoHeight * scale)
    c.getContext('2d')!.drawImage(v, 0, 0, c.width, c.height)
    return new Promise((resolve) => c.toBlob((b) => resolve(b), 'image/jpeg', quality))
  }, [])

  useEffect(() => stopTracks, [])

  return { on, facing, canFlip, error, start, stop, flip, attach, capture, clearError: () => setError(null) }
}

export type Camera = ReturnType<typeof useCamera>
