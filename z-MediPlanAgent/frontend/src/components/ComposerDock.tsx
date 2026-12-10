import { useCallback, useRef } from 'react'
import type { ComponentProps, Ref } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { Composer } from './Composer'
import type { Turn } from '../features/chat/runEvents'
import { DecisionCard } from '../features/decision/DecisionCard'
import type { DecisionFocus } from '../features/decision/DecisionCard'
import { decisionPending } from '../features/decision/decision-types'
import type { DecisionAnswer, DecisionScope, SiteSelectionAction } from '../features/decision/decision-types'
import './composer.css'

export function ComposerDock({ dockRef, turn, focus, onDecision, onSiteSelection, ...composer }: Omit<ComponentProps<typeof Composer>, 'inputRef'> & {
  dockRef: Ref<HTMLDivElement>
  turn?: Turn
  focus: DecisionFocus | null
  onDecision: (scope: DecisionScope, answer: DecisionAnswer) => void
  onSiteSelection: (scope: DecisionScope, action: SiteSelectionAction) => void
}) {
  const input = useRef<HTMLTextAreaElement>(null)
  const reduced = useReducedMotion()
  const records = turn ? Array.from(turn.decisions.values()).filter(decisionPending) : []
  const returnFocus = useCallback(() => input.current?.focus({ preventScroll: true }), [])
  return (
    <div ref={dockRef} className="compose-dock">
      <AnimatePresence initial={false}>
        {turn && records.length > 0 && <motion.div className="decision-layer" key={turn.id}
          initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }}
          transition={{ duration: reduced ? 0 : 0.26, ease: [0.22, 1, 0.36, 1] }}>
          <div className="decision-layer-inner">
            <DecisionCard turnId={turn.id} records={records} focus={focus} onAnswer={onDecision}
              agents={turn.nodes.map(node => node.agent)} onSiteSelection={onSiteSelection} onReturnFocus={returnFocus} />
          </div>
        </motion.div>}
      </AnimatePresence>
      <Composer {...composer} inputRef={input} />
    </div>
  )
}
