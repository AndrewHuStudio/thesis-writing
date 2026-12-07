import { motion, useReducedMotion } from 'motion/react'

// Adapted from the legacy Motion-Primitives TextShimmer.
export function Thinking({ label }: { label: string }) {
  const reduced = useReducedMotion()
  return (
    <motion.span role="status" className="chat-thinking"
      initial={false}
      animate={{ backgroundPosition: reduced ? '100% center' : ['100% center', '0% center'] }}
      transition={{ duration: 1.4, repeat: reduced ? 0 : Infinity, ease: 'linear' }}>
      {label}
    </motion.span>
  )
}
