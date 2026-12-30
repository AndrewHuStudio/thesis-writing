import { useEffect, useRef, useState } from 'react'
import { mockConversation } from '../../mocks/conversation'
import type { MockStep } from '../../mocks/conversation'
import { mockDecisionResponse } from '../../mocks/decision-study'
import { mockBoundaryResult } from '../../mocks/decisions'
import type { BatchScope, DecisionDraft, DecisionScope, SiteSelectionAction } from '../decision/decision-types'
import { applyEvent, createTurn, isTerminal } from './runEvents'
import type { Message, RunEvent, Turn } from './runEvents'

type Playback = {
  turn: Turn
  steps: MockStep[]
  index: number
  timer?: number
  receipts: Set<number>
}

export function useCrewDemo() {
  const [turns, setTurns] = useState<Turn[]>([])
  const running = useRef<Playback | null>(null)
  const count = useRef(0)
  const attempts = useRef(0)

  useEffect(() => () => {
    if (running.current) clear(running.current)
  }, [])

  function clear(session: Playback) {
    window.clearTimeout(session.timer)
    session.receipts.forEach(timer => window.clearTimeout(timer))
    running.current = null
  }

  function receive(session: Playback, event: RunEvent) {
    if (running.current !== session) return false
    const next = applyEvent(session.turn, event, Date.now())
    if (next === session.turn) return false
    session.turn = next
    setTurns(current => current.map(turn => turn.id === next.id ? next : turn))
    if (isTerminal(next.status)) clear(session)
    return true
  }

  function schedule(session: Playback) {
    if (running.current !== session || session.timer !== undefined) return
    const step = session.steps[session.index]
    if (!step) { clear(session); return }
    if ('waitForBatch' in step) {
      const batch = session.turn.decisionBatch
      if (batch?.id !== step.waitForBatch || !batch.resumed) return
      session.index++
      schedule(session)
      return
    }
    session.timer = window.setTimeout(() => {
      session.timer = undefined
      if (running.current !== session) return
      session.index++
      receive(session, typeof step.event === 'function' ? step.event(session.turn) : step.event)
      schedule(session)
    }, step.delay)
  }

  function saveDecisionDraft(scope: DecisionScope, draft: DecisionDraft) {
    const session = running.current
    return Boolean(session && receive(session, { type: 'decision-draft', ...scope, draft }))
  }

  function submitDecisionBatch(scope: BatchScope) {
    const session = running.current
    if (!session || session.turn.id !== scope.turnId) return
    const attemptId = `attempt-${++attempts.current}`
    if (!receive(session, { type: 'decision-batch-submit', ...scope, attemptId })) return
    for (const { event, delay } of mockDecisionResponse(session.turn.decisionBatch!)) {
      const timer = window.setTimeout(() => {
        session.receipts.delete(timer)
        if (receive(session, event)) schedule(session)
      }, delay)
      session.receipts.add(timer)
    }
  }

  function selectSite(scope: DecisionScope, action: SiteSelectionAction) {
    const session = running.current
    if (!session || session.turn.id !== scope.turnId) return
    const batch = session.turn.decisionBatch
    const site = batch?.id === scope.batchId ? batch.records.get(scope.decisionId)?.site : undefined
    if (!site) return
    if (action.type === 'select') {
      receive(session, { type: 'decision-site-select', ...scope,
        selection: { attemptId: `boundary-${++attempts.current}`, target: action.target } })
    } else if (site.selection?.attemptId === action.attemptId) {
      const result = mockBoundaryResult(site, action.outcome)
      if (result) receive(session, { type: 'decision-site-result', ...scope, result })
    }
  }

  function send(message: Message) {
    if (running.current) return false
    const id = String(count.current++)
    const steps = mockConversation(id)
    const turn = createTurn(id, message, Date.now())
    const session: Playback = { turn, steps, index: 0, receipts: new Set() }
    running.current = session
    setTurns(current => [...current, turn])
    schedule(session)
    return true
  }

  function stop() {
    const session = running.current
    if (!session) return
    receive(session, { type: 'status', status: 'stopped', label: '已停止模拟执行' })
  }

  return { turns, send, stop, saveDecisionDraft, submitDecisionBatch, selectSite }
}
