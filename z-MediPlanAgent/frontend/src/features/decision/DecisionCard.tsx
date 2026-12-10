import { useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useIsPresent } from 'motion/react'
import { Icon } from '../../components/ComposerIcon'
import { AgentMark } from '../crew/AgentMark'
import type { CrewAgent } from '../crew/crew-shared'
import { DecisionContent } from './DecisionContent'
import { decisionSubmitting } from './decision-types'
import type { DecisionAnswer, DecisionDraft, DecisionRecord, DecisionScope, SiteSelectionAction } from './decision-types'
import './decision.css'

export type DecisionFocus = { id: string }

export function DecisionCard({ records, turnId, agents, focus, onAnswer, onSiteSelection, onReturnFocus }: {
  records: DecisionRecord[]
  turnId: string
  agents: CrewAgent[]
  focus: DecisionFocus | null
  onAnswer: (scope: DecisionScope, answer: DecisionAnswer) => void
  onSiteSelection: (scope: DecisionScope, action: SiteSelectionAction) => void
  onReturnFocus: () => void
}) {
  const [cursor, setCursor] = useState({ id: records[0].request.id, index: 0 })
  const [drafts, setDrafts] = useState<Record<string, DecisionDraft>>({})
  const root = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const previous = useRef<{ id: string; index: number } | undefined>(undefined)
  const handledFocus = useRef<DecisionFocus | null>(null)
  const isPresent = useIsPresent()
  const found = records.findIndex(record => record.request.id === cursor.id)
  const index = found >= 0 ? found : (previous.current?.index ?? cursor.index) % records.length
  const record = records[index]
  const { request } = record
  const scope = { turnId, decisionId: request.id, taskId: request.taskId }
  const agent = agents.find(agent => agent.id === request.agentId)

  useLayoutEffect(() => {
    if (!focus || handledFocus.current === focus) return
    handledFocus.current = focus
    const target = records.findIndex(item => item.request.id === focus.id)
    if (target < 0) return
    setCursor({ id: focus.id, index: target })
    heading.current?.focus({ preventScroll: true })
  }, [focus, records])

  useLayoutEffect(() => {
    if (previous.current && previous.current.id !== request.id && document.activeElement === document.body)
      heading.current?.focus({ preventScroll: true })
    previous.current = { id: request.id, index }
    if (found < 0) setCursor({ id: request.id, index })
  }, [found, request.id, index])

  useLayoutEffect(() => {
    if (!isPresent && (root.current?.contains(document.activeElement) || document.activeElement === document.body))
      onReturnFocus()
  }, [isPresent, onReturnFocus])

  function page(step: number) {
    const next = (index + step + records.length) % records.length
    setCursor({ id: records[next].request.id, index: next })
  }

  function pageKeys(event: KeyboardEvent<HTMLElement>) {
    if (records.length < 2 || event.altKey || event.metaKey || event.ctrlKey || event.nativeEvent.isComposing ||
      event.target instanceof HTMLInputElement) return
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    page(event.key === 'ArrowLeft' ? -1 : 1)
  }

  return (
    <section ref={root} className="decision-card" data-site={Boolean(record.site) || undefined} aria-labelledby="decision-question"
      aria-busy={decisionSubmitting(record) || undefined} inert={!isPresent} onKeyDown={pageKeys}>
      <header className="decision-heading">
        {agent && <span className="decision-agent"><AgentMark name={agent.name} color={agent.color} />{agent.name}</span>}
        <h2 ref={heading} tabIndex={-1} id="decision-question">{request.question}</h2>
        {records.length > 1 && <nav className="decision-pager" aria-label="切换待决事项">
          <button type="button" aria-label="上一项决策" onClick={() => page(-1)}><Icon name="previous" /></button>
          <span aria-live="polite">{index + 1}/{records.length}</span>
          <button type="button" aria-label="下一项决策" onClick={() => page(1)}><Icon name="next" /></button>
        </nav>}
      </header>
      <DecisionContent key={request.id} record={record} draft={drafts[request.id] ?? {}}
        onDraft={draft => setDrafts(current => ({ ...current, [request.id]: draft }))}
        onSiteSelection={action => onSiteSelection(scope, action)} onAnswer={answer => onAnswer(scope, answer)} />
    </section>
  )
}
