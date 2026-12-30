import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { ComposerDock } from '../components/ComposerDock'
import type { ComposerPrompt } from '../components/Composer'
import { Conversation } from '../features/chat/Conversation'
import { isTerminal } from '../features/chat/runEvents'
import type { Submission } from '../contracts/intake'
import { Welcome } from '../features/welcome/Welcome'
import type { DecisionFocus } from '../features/decision/DecisionCard'

import type { Turn } from '../features/chat/runEvents'
import type { BatchScope, DecisionDraft, DecisionScope, SiteSelectionAction } from '../features/decision/decision-types'

type ShellSession = {
  turns: Turn[]
  send: (input: Submission) => boolean | Promise<boolean>
  stop: () => void
  saveDecisionDraft: (scope: DecisionScope, draft: DecisionDraft) => boolean
  submitDecisionBatch: (scope: BatchScope) => void
  selectSite: (scope: DecisionScope, action: SiteSelectionAction) => void
}

export function Shell({ session, demo = false }: { session: ShellSession; demo?: boolean }) {
  const [draftPrompt, setDraftPrompt] = useState<ComposerPrompt | null>(null)
  const followUp = useCallback((prompt: string) => setDraftPrompt({ prompt, mode: 'append' }), [])
  const { turns, send, stop, saveDecisionDraft, submitDecisionBatch, selectSite } = session
  const [decisionFocus, setDecisionFocus] = useState<DecisionFocus | null>(null)
  const revealDecision = useCallback((id: string) => setDecisionFocus({ id }), [])
  const dock = useRef<HTMLDivElement>(null)
  const origin = useRef<number | null>(null)
  const reduced = useReducedMotion()
  const active = turns.at(-1)
  const docked = Boolean(active)
  const busy = Boolean(active && !isTerminal(active.status))

  useLayoutEffect(() => {
    const element = dock.current
    const start = origin.current
    if (!docked || !element || start === null) return
    origin.current = null
    if (reduced) return
    const offset = start - element.getBoundingClientRect().top
    const animation = element.animate(
      [{ transform: `translateY(${offset}px)` }, { transform: 'translateY(0)' }],
      { duration: 360, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
    )
    return () => animation.cancel()
  }, [docked, reduced])

  function submit(message: Submission) {
    if (!docked && dock.current) origin.current = dock.current.getBoundingClientRect().top
    setDecisionFocus(null)
    return send(message)
  }

  return (
    <main className="welcome mediplan-shell" data-chat={docked || undefined}>
      <AnimatePresence initial={false}>
        {!docked && <motion.section key="welcome" className="welcome-stage" aria-label="MediPlan 首页"
          exit={{ opacity: 0 }} transition={{ duration: reduced ? 0 : 0.25 }}>
          <Welcome onShortcut={prompt => setDraftPrompt({ prompt, mode: 'shortcut' })} />
        </motion.section>}
      </AnimatePresence>
      {docked && <Conversation turns={turns} onSuggestion={followUp} onDecision={revealDecision} demo={demo} />}
      <ComposerDock dockRef={dock} draftPrompt={draftPrompt} busy={busy} docked={docked}
        turn={busy ? active : undefined} focus={decisionFocus} onDecisionDraft={saveDecisionDraft}
        onDecisionSubmit={submitDecisionBatch}
        onSiteSelection={selectSite} onSend={submit} onStop={stop} demo={demo} />
    </main>
  )
}
