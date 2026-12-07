import { useEffect, useRef } from 'react'
import { createWelcomeRenderer } from './renderWelcomeScene'

export function WelcomeBackground() {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    const surface = canvas?.parentElement
    if (!canvas || !ctx || !surface) return

    const render = createWelcomeRenderer(ctx)
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)')
    const pointer = { x: 0, y: 0, strength: 0 }
    let width = 0
    let height = 0
    let frame = 0
    let time = 1.85
    let previous = 0
    let inside = false

    function draw() {
      render(width, height, time, pointer)
    }

    function animate(now: number) {
      const delta = previous ? Math.min(.12, (now - previous) / 1000) : 0
      previous = now
      time += delta
      pointer.strength += (Number(inside) - pointer.strength) * (1 - Math.exp(-(inside ? 17 : 11) * delta))
      draw()
      frame = requestAnimationFrame(animate)
    }

    function updatePlayback() {
      cancelAnimationFrame(frame)
      previous = 0
      if (reducedMotion.matches) {
        pointer.strength = 0
        draw()
      } else if (!document.hidden) {
        frame = requestAnimationFrame(animate)
      }
    }

    function move(event: PointerEvent) {
      if (event.pointerType === 'touch') return
      const rect = surface!.getBoundingClientRect()
      pointer.x = event.clientX - rect.left
      pointer.y = event.clientY - rect.top
      inside = true
    }

    function leave() {
      inside = false
    }

    const resize = new ResizeObserver(([entry]) => {
      if (!entry) return
      width = entry.contentRect.width
      height = entry.contentRect.height
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      draw()
    })
    resize.observe(canvas)
    surface.addEventListener('pointermove', move)
    surface.addEventListener('pointerleave', leave)
    reducedMotion.addEventListener('change', updatePlayback)
    document.addEventListener('visibilitychange', updatePlayback)
    updatePlayback()

    return () => {
      cancelAnimationFrame(frame)
      resize.disconnect()
      surface.removeEventListener('pointermove', move)
      surface.removeEventListener('pointerleave', leave)
      reducedMotion.removeEventListener('change', updatePlayback)
      document.removeEventListener('visibilitychange', updatePlayback)
    }
  }, [])

  return <canvas ref={canvasRef} className="welcome-background" aria-hidden="true" />
}
