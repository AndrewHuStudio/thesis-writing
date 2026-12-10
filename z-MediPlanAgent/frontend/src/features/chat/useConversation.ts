import { useEffect, useRef, useState } from 'react'
import { mockConversation } from '../../mocks/conversation'
import type { MockStep } from '../../mocks/conversation'
import { mockAnswer } from '../../mocks/answers'
import { designStudy } from '../../mocks/design-study'
import { mockDecisionReceipt } from '../../mocks/decision-study'
import { mockBoundaryResult } from '../../mocks/decisions'
import { shortcuts } from '../welcome/shortcuts'
import type { DecisionAnswer, DecisionScope, SiteSelectionAction } from '../decision/decision-types'
import { applyEvent, createTurn, isTerminal } from './runEvents'
import type { Message, RunEvent, Turn } from './runEvents'

type Playback = {
  turn: Turn
  steps: MockStep[]
  index: number
  timer?: number
  receipts: Set<number>
}

export function useConversation() {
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
    if ('waitForDecisions' in step) {
      if (!step.waitForDecisions.every(id => session.turn.decisions.get(id)?.resumed)) return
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

  function submitDecision(scope: DecisionScope, answer: DecisionAnswer) {
    const session = running.current
    if (!session || session.turn.id !== scope.turnId) return
    const record = session.turn.decisions.get(scope.decisionId)
    if (!record) return
    const attemptId = `attempt-${++attempts.current}`
    const submission = { ...scope, attemptId, answer }
    if (!receive(session, { type: 'decision-submit', ...submission })) return
    const timer = window.setTimeout(() => {
      session.receipts.delete(timer)
      const receipt = mockDecisionReceipt(record.request, submission, record.site)
      if (receive(session, { type: 'decision-receipt', ...scope, receipt }) && receipt.status === 'accepted') {
        receive(session, { type: 'decision-resume', ...scope, attemptId })
        schedule(session)
      }
    }, 450)
    session.receipts.add(timer)
  }

  function selectSite(scope: DecisionScope, action: SiteSelectionAction) {
    const session = running.current
    if (!session || session.turn.id !== scope.turnId) return
    const site = session.turn.decisions.get(scope.decisionId)?.site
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
    if (running.current) return
    const index = count.current++
    const id = String(index)
    const fullDecisionDemo = new URLSearchParams(window.location.search).get('mock') === 'decision'
    const study = designStudy(message) ?? (fullDecisionDemo
      ? designStudy({ text: shortcuts[0].prompt, attachments: [] }) : undefined)
    const steps = study ? mockConversation(index, study, fullDecisionDemo)
      : mockAnswer(message) ?? mockConversation(index)
    const turn = createTurn(id, message, Date.now())
    const session: Playback = { turn, steps, index: 0, receipts: new Set() }
    running.current = session
    setTurns(current => [...current, turn])
    schedule(session)
  }

  function stop() {
    const session = running.current
    if (!session) return
    receive(session, { type: 'status', status: 'stopped', label: '已停止模拟执行' })
  }

  return { turns, send, stop, submitDecision, selectSite }
}
