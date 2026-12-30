import { animate, motion, useMotionValue, useReducedMotion } from 'motion/react'
import { useEffect } from 'react'
import type { AriaRole, ReactNode } from 'react'

const rest = '100% center'
const sweepTransition = { duration: 1.4, repeat: Infinity, ease: 'linear' } as const

export function TextShimmer({ active, className, role, children }: {
  active: boolean
  className?: string
  role?: AriaRole
  children: ReactNode
}) {
  const reduced = useReducedMotion()
  const playing = active && !reduced
  const backgroundPosition = useMotionValue(rest)

  useEffect(() => {
    backgroundPosition.jump(rest)
    if (!playing) return
    const playback = animate(backgroundPosition, [rest, '0% center'], sweepTransition)
    return () => playback.stop()
  }, [backgroundPosition, playing])

  return (
    <motion.span className={className} role={role}
      data-shimmer-active={playing || undefined}
      style={{ backgroundPosition }}>
      {children}
    </motion.span>
  )
}
