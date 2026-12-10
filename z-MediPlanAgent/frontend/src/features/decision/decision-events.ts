import type { Turn } from '../chat/runEvents.ts'
import { decisionPending, decisionSubmitting, matchesAnswer } from './decision-types.ts'
import type { DecisionEvent } from './decision-types.ts'
import { acceptBoundaryResult, emptySite, selectBoundary, siteConfirmation } from './site-boundaries.ts'

export function applyDecisionEvent(turn: Turn, event: DecisionEvent): Turn {
  if (event.turnId !== turn.id) return turn
  if (event.type === 'decision-request') {
    if (turn.decisions.has(event.request.id)) return turn
    const request = event.request
    return { ...turn, streaming: undefined, thinking: '', decisions: new Map(turn.decisions).set(request.id, {
      request, site: request.kind === 'rhino-action' && request.action === 'site-boundaries' ? emptySite : undefined,
    }) }
  }

  const current = turn.decisions.get(event.decisionId)
  if (!current || current.request.taskId !== event.taskId) return turn
  const decisions = new Map(turn.decisions)
  switch (event.type) {
    case 'decision-site-select':
    case 'decision-site-result': {
      if (!current.site || !decisionPending(current) || decisionSubmitting(current)) return turn
      const site = event.type === 'decision-site-select' ? selectBoundary(current.site, event.selection)
        : acceptBoundaryResult(current.site, event.result)
      if (site === current.site) return turn
      return { ...turn, decisions: decisions.set(event.decisionId, { ...current, site }) }
    }
    case 'decision-submit':
      if (!decisionPending(current) || decisionSubmitting(current) ||
        current.submission?.attemptId === event.attemptId || !matchesAnswer(current.request, event.answer)) return turn
      if (event.answer.kind === 'rhino-action' && event.answer.action === 'site-boundaries') {
        const confirmed = current.site && siteConfirmation(current.site)
        if (!confirmed || confirmed.redlineId !== event.answer.redlineId ||
          confirmed.setbackId !== event.answer.setbackId) return turn
      }
      return { ...turn, decisions: decisions.set(event.decisionId, { ...current, submission: event, receipt: undefined }) }
    case 'decision-receipt': {
      const { receipt } = event
      if (!decisionSubmitting(current) || current.submission?.attemptId !== receipt.attemptId) return turn
      const blocks = receipt.status === 'accepted' ? [...turn.blocks, {
        kind: 'decision' as const, id: `decision:${event.decisionId}`,
        question: current.request.question, summary: receipt.summary,
      }] : turn.blocks
      return { ...turn, decisions: decisions.set(event.decisionId, { ...current, receipt }), blocks }
    }
    case 'decision-resume':
      if (current.receipt?.status !== 'accepted' || current.receipt.attemptId !== event.attemptId || current.resumed) return turn
      return { ...turn, decisions: decisions.set(event.decisionId, { ...current, resumed: true }) }
  }
}
