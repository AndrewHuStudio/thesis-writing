import type { Turn } from '../chat/runEvents.ts'
import { batchAnswers, batchSubmitting, referencedSite, sameSite } from './decision-batch.ts'
import type { DecisionBatch, DecisionEvent } from './decision-types.ts'
import { acceptBoundaryResult, emptySite, selectBoundary } from './site-boundaries.ts'

export function applyDecisionEvent(turn: Turn, event: DecisionEvent): Turn {
  if (event.turnId !== turn.id) return turn
  const active = turn.decisionBatch
  const batch: DecisionBatch | undefined = active?.id === event.batchId ? active : undefined
  const update = (next: DecisionBatch): Turn => ({ ...turn, decisionBatch: next })

  if (event.type === 'decision-request') {
    if ((!batch && active && !active.resumed) || batch?.receipt?.status === 'accepted' ||
      batch?.records.has(event.request.id)) return turn
    const request = event.request
    const records = new Map(batch?.records).set(request.id, {
      request, site: request.kind === 'rhino-action' && request.action === 'site-boundaries' ? emptySite : undefined,
    })
    // Additional requirements reopen collection and supersede an in-flight snapshot.
    return { ...update({ id: event.batchId, ready: false, records }), streaming: undefined, thinking: '' }
  }
  if (!batch) return turn

  switch (event.type) {
    case 'decision-batch-ready':
      if (batch.ready || event.decisionIds.length !== batch.records.size ||
        [...batch.records.keys()].some((id, index) => id !== event.decisionIds[index])) return turn
      return update({ ...batch, ready: true })
    case 'decision-batch-submit': {
      const answers = batchAnswers(batch)
      if (!answers || batch.submission?.attemptId === event.attemptId) return turn
      return update({ ...batch, submission: { turnId: event.turnId, batchId: event.batchId,
        attemptId: event.attemptId, answers }, receipt: undefined })
    }
    case 'decision-batch-receipt': {
      const { receipt } = event
      const submission = batch.submission
      if (!submission || !batchSubmitting(batch) || submission.attemptId !== receipt.attemptId) return turn
      if (receipt.status === 'accepted') {
        const summaries = new Map(receipt.results.map(result => [result.decisionId, result.summary]))
        if (summaries.size !== receipt.results.length || summaries.size !== submission.answers.length ||
          submission.answers.some(answer => !summaries.get(answer.decisionId)?.trim())) return turn
        const items = submission.answers.map(({ decisionId }) => ({
          id: decisionId,
          question: batch.records.get(decisionId)!.request.question, summary: summaries.get(decisionId)!,
        }))
        const blocks = items.length ? [...turn.blocks, { kind: 'decision' as const, id: `decision:${batch.id}`, items }] : turn.blocks
        return { ...update({ ...batch, receipt }), blocks }
      }
      const records = new Map(batch.records)
      const record = receipt.decisionId && records.get(receipt.decisionId)
      if (record) records.set(record.request.id, { ...record, issue: receipt.message })
      return update({ ...batch, receipt, records })
    }
    case 'decision-batch-resume':
      if (batch.resumed || batch.receipt?.status !== 'accepted' || batch.receipt.attemptId !== event.attemptId) return turn
      return update({ ...batch, resumed: true })
    default: {
      if (batchSubmitting(batch) || batch.receipt?.status === 'accepted') return turn
      const current = batch.records.get(event.decisionId)
      if (!current || current.request.taskId !== event.taskId) return turn
      const records = new Map(batch.records)
      if (event.type === 'decision-draft') {
        records.set(event.decisionId, { ...current, draft: event.draft, issue: undefined })
      } else {
        if (!current.site) return turn
        const site = event.type === 'decision-site-select' ? selectBoundary(current.site, event.selection)
          : acceptBoundaryResult(current.site, event.result)
        if (site === current.site) return turn
        records.set(event.decisionId, { ...current, site, issue: undefined })
        if (event.type === 'decision-site-result' && (event.result.status === 'confirmed' || event.result.status === 'invalid')) {
          for (const [id, record] of records) {
            const request = record.request
            if (request.kind === 'rhino-action' && 'siteDecisionId' in request && request.siteDecisionId === event.decisionId &&
              record.draft?.site && !sameSite(record.draft.site, referencedSite(record, { ...batch, records })))
              records.set(id, { ...record, draft: undefined, issue: undefined })
          }
        }
      }
      return update({ ...batch, records })
    }
  }
}
