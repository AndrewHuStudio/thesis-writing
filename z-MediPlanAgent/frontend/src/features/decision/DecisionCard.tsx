import { useId, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useIsPresent } from 'motion/react'
import { Icon } from '../../components/ComposerIcon'
import { AgentMark } from '../crew/AgentMark'
import type { CrewAgent } from '../crew/crew-shared'
import { DecisionContent } from './DecisionContent'
import { batchAnswers, batchSubmitting, draftAnswer, referencedSite } from './decision-batch'
import type { BatchScope, DecisionBatch, DecisionDraft, DecisionScope, SiteSelectionAction } from './decision-types'
import './decision.css'

export type DecisionFocus = { id: string }

export function DecisionCard({ batch, turnId, agents, focus, onDraft, onSubmit, onSiteSelection, onReturnFocus }: {
  batch: DecisionBatch
  turnId: string
  agents: CrewAgent[]
  focus: DecisionFocus | null
  onDraft: (scope: DecisionScope, draft: DecisionDraft) => boolean
  onSubmit: (scope: BatchScope) => void
  onSiteSelection: (scope: DecisionScope, action: SiteSelectionAction) => void
  onReturnFocus: () => void
}) {
  const records = [...batch.records.values()]
  const [cursor, setCursor] = useState(records[0].request.id)
  const headingId = useId()
  const root = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const previousSite = useRef({ id: '', answered: false })
  const handledFocus = useRef<DecisionFocus | null>(null)
  const isPresent = useIsPresent()
  const index = Math.max(0, records.findIndex(record => record.request.id === cursor))
  const record = records[index]
  const { request } = record
  const scope = { turnId, batchId: batch.id, decisionId: request.id, taskId: request.taskId }
  const agent = agents.find(agent => agent.id === request.agentId)
  const busy = batchSubmitting(batch)
  const canSubmit = Boolean(batchAnswers(batch))
  const last = index === records.length - 1
  const nextId = records[index + 1]?.request.id
  const complete = !record.issue && Boolean(draftAnswer(record, batch))
  const siteAnswered = Boolean(record.site && !record.site.notice && complete)
  const failed = batch.receipt && batch.receipt.status !== 'accepted' ? batch.receipt : undefined

  function go(target: number) {
    if (!records[target]) return
    setCursor(records[target].request.id)
    heading.current?.focus({ preventScroll: true })
  }

  useLayoutEffect(() => {
    if (!focus || handledFocus.current === focus || !batch.records.has(focus.id)) return
    handledFocus.current = focus
    setCursor(focus.id)
    heading.current?.focus({ preventScroll: true })
  }, [focus, batch.records])

  useLayoutEffect(() => {
    if (!failed) return
    if (failed.decisionId) setCursor(failed.decisionId)
    heading.current?.focus({ preventScroll: true })
  }, [failed])

  useLayoutEffect(() => {
    const before = previousSite.current
    previousSite.current = { id: request.id, answered: siteAnswered }
    if (before.id === request.id && !before.answered && siteAnswered && nextId) {
      setCursor(nextId)
      heading.current?.focus({ preventScroll: true })
    }
  }, [request.id, siteAnswered, nextId])

  useLayoutEffect(() => {
    if (!isPresent && (root.current?.contains(document.activeElement) || document.activeElement === document.body))
      onReturnFocus()
  }, [isPresent, onReturnFocus])

  function pageKeys(event: KeyboardEvent<HTMLElement>) {
    if (event.altKey || event.metaKey || event.ctrlKey || event.nativeEvent.isComposing ||
      event.target instanceof HTMLInputElement) return
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    go(index + (event.key === 'ArrowLeft' ? -1 : 1))
  }

  return (
    <section ref={root} className="decision-card" data-site={Boolean(record.site) || undefined}
      data-batch-state={busy ? 'submitting' : batch.ready ? 'ready' : 'collecting'}
      aria-labelledby={headingId} inert={!isPresent} onKeyDown={pageKeys}>
      <header className="decision-heading">
        {agent && <span className="decision-agent"><AgentMark name={agent.name} color={agent.color} />{agent.name}</span>}
        <h2 ref={heading} tabIndex={-1} id={headingId}>{request.question}
          {request.kind === 'multi-select' && <small className="decision-multi">多选</small>}
        </h2>
        <nav className="decision-pager" aria-label="切换待决事项">
          {(canSubmit || busy) && <button type="button" className="decision-final" aria-label="提交全部决策"
            disabled={!canSubmit} onClick={() => onSubmit({ turnId, batchId: batch.id })}>
            <Icon name="checkCircle" />
          </button>}
          <div className="decision-dots">
            {records.map((item, target) => {
              const answered = !item.issue && Boolean(draftAnswer(item, batch))
              return <button type="button" key={item.request.id} className="decision-dot" data-answered={answered}
                aria-current={target === index ? 'step' : undefined}
                aria-label={`第 ${target + 1} 项，${item.request.question}，${answered ? '已回答' : '未完成'}`}
                onClick={() => go(target)}>
                <svg viewBox="0 0 12 12" aria-hidden="true">
                  <circle className="decision-dot-ring" cx="6" cy="6" r="5" />
                  {target === index && <circle cx="6" cy="6" r="2" fill="currentColor" />}
                </svg>
              </button>
            })}
          </div>
          {records.length > 1 && <button type="button" aria-label="上一项决策" disabled={index === 0}
            onClick={() => go(index - 1)}><Icon name="previous" /></button>}
          {records.length > 1 && <button type="button" aria-label="下一项决策" disabled={last}
            onClick={() => go(index + 1)}><Icon name="next" /></button>}
        </nav>
      </header>
      <DecisionContent key={request.id} record={record} busy={busy} answered={complete}
        siteReference={referencedSite(record, batch)}
        onDraft={(draft, advance) => { if (onDraft(scope, draft) && advance) go(index + 1) }}
        onAdvance={() => go(index + 1)} onSiteSelection={action => onSiteSelection(scope, action)}>
        {busy && <p className="decision-feedback" role="status">正在提交全部决策…</p>}
        {record.issue && <p className="decision-feedback" role="alert">{record.issue}</p>}
        {failed && !failed.decisionId && <p className="decision-feedback" role="alert">{failed.message}</p>}
      </DecisionContent>
    </section>
  )
}
