import { siteConfirmation } from './site-boundaries.ts'
import type { DecisionAnswer, DecisionBatch, DecisionRecord, SiteReference } from './decision-types.ts'

export function batchSubmitting(batch: DecisionBatch) {
  return Boolean(batch.submission && !batch.receipt)
}

export function sameSite(left?: SiteReference, right?: SiteReference) {
  return Boolean(left && right && left.redlineId === right.redlineId && left.setbackId === right.setbackId)
}

export function referencedSite(record: DecisionRecord, batch: DecisionBatch) {
  const request = record.request
  if (request.kind !== 'rhino-action' || !('siteDecisionId' in request) || !request.siteDecisionId) return
  const site = batch.records.get(request.siteDecisionId)?.site
  return site && siteConfirmation(site)
}

export function draftAnswer(record: DecisionRecord, batch: DecisionBatch): DecisionAnswer | undefined {
  const { request, draft, site } = record
  const text = draft?.text?.trim()
  const selected = draft?.selected ?? []
  switch (request.kind) {
    case 'choice':
      if (text && request.allowCustom !== false) return { kind: 'text', value: text }
      if (selected.length === 1 && request.options.some(option => option.id === selected[0]))
        return { kind: 'choice', optionId: selected[0] }
      return
    case 'input':
      if (text && (request.inputMode !== 'decimal' || (/^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/.test(text) &&
        Number.isFinite(Number(text))))) return { kind: 'text', value: text }
      return
    case 'multi-select': {
      const custom = request.allowCustom ? text : undefined
      if ((selected.length || custom) && new Set(selected).size === selected.length &&
        selected.every(id => request.options.some(option => option.id === id)))
        return { kind: 'multi-select', optionIds: selected, ...(custom && { text: custom }) }
      return
    }
    case 'rhino-action': {
      if (request.action === 'site-boundaries') {
        const confirmation = site && siteConfirmation(site)
        if (confirmation) return { kind: 'rhino-action', action: request.action, ...confirmation }
      } else if (!draft?.picking && draft?.selection &&
        (!request.siteDecisionId || sameSite(draft.site, referencedSite(record, batch)))) {
        return { kind: 'rhino-action', action: request.action, selection: draft.selection, site: draft.site }
      }
    }
  }
}

export function batchAnswers(batch: DecisionBatch) {
  if (!batch.ready || !batch.records.size || batchSubmitting(batch) || batch.receipt?.status === 'accepted') return
  const answers = []
  for (const record of batch.records.values()) {
    if (record.issue || record.site?.selection || record.draft?.picking) return
    const answer = draftAnswer(record, batch)
    if (answer) answers.push({ decisionId: record.request.id, taskId: record.request.taskId, answer })
    else if (record.request.required !== false) return
  }
  return answers
}