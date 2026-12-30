import { useCallback, useRef } from 'react'
import type { ComponentProps, Ref } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { Composer } from './Composer'
import type { Turn } from '../features/chat/runEvents'
import { DecisionCard } from '../features/decision/DecisionCard'
import type { DecisionFocus } from '../features/decision/DecisionCard'
import type { BatchScope, DecisionDraft, DecisionScope, SiteSelectionAction } from '../features/decision/decision-types'
import './composer.css'

export function ComposerDock({ dockRef, turn, focus, onDecisionDraft, onDecisionSubmit, onSiteSelection, ...composer }: Omit<ComponentProps<typeof Composer>, 'inputRef'> & {
  dockRef: Ref<HTMLDivElement>
  turn?: Turn
  focus: DecisionFocus | null
  onDecisionDraft: (scope: DecisionScope, draft: DecisionDraft) => boolean
  onDecisionSubmit: (scope: BatchScope) => void
  onSiteSelection: (scope: DecisionScope, action: SiteSelectionAction) => void
}) {
  const input = useRef<HTMLTextAreaElement>(null)
  const reduced = useReducedMotion()
  const batch = turn?.decisionBatch
  const returnFocus = useCallback(() => input.current?.focus({ preventScroll: true }), [])
  return (
    <div ref={dockRef} className="compose-dock">
      <AnimatePresence initial={false}>
        {turn && batch && batch.receipt?.status !== 'accepted' && <motion.div className="decision-layer" key={`${turn.id}:${batch.id}`}
          initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }}
          transition={{ duration: reduced ? 0 : 0.26, ease: [0.22, 1, 0.36, 1] }}>
          <div className="decision-layer-inner">
            <DecisionCard turnId={turn.id} batch={batch} focus={focus} onDraft={onDecisionDraft} onSubmit={onDecisionSubmit}
              agents={turn.nodes.map(node => node.agent)} onSiteSelection={onSiteSelection} onReturnFocus={returnFocus} />
          </div>
        </motion.div>}
      </AnimatePresence>
      <Composer {...composer} inputRef={input} />
    </div>
  )
}
