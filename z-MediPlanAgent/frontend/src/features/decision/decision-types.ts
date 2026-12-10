import type { BoundaryKind, BoundaryResult, SiteBoundaries, SiteSelection } from './site-boundaries'

type Option = { id: string; label: string; description?: string; recommended?: boolean }
type RhinoAction = 'redline' | 'setback' | 'entrance'

export type DecisionRequest = {
  id: string
  taskId: string
  agentId: string
  question: string
  description?: string
} & (
  | { kind: 'choice'; options: Option[]; confirmSelection?: boolean }
  | { kind: 'multi-select'; options: Option[] }
  | { kind: 'input'; label: string; unit?: string; inputMode?: 'decimal' }
  | { kind: 'approval'; change: string }
  | { kind: 'rhino-action'; action: RhinoAction; label: string }
  | { kind: 'rhino-action'; action: 'site-boundaries' }
)

export type DecisionAnswer =
  | { kind: 'choice'; optionId: string }
  | { kind: 'text'; value: string }
  | { kind: 'multi-select'; optionIds: string[] }
  | { kind: 'approval'; approved: boolean }
  | { kind: 'rhino-action'; action: RhinoAction; selection: string | null }
  | { kind: 'rhino-action'; action: 'site-boundaries'; redlineId: string; setbackId: string }

export type DecisionScope = { turnId: string; decisionId: string; taskId: string }
export type Submission = DecisionScope & { attemptId: string; answer: DecisionAnswer }
type FailedReceipt = { status: 'rejected' | 'failed' | 'cancelled' | 'expired'; message: string }
export type Receipt = { attemptId: string } & ({ status: 'accepted'; summary: string } | FailedReceipt)

export type DecisionEvent =
  | { type: 'decision-request'; turnId: string; request: DecisionRequest }
  | ({ type: 'decision-submit' } & Submission)
  | ({ type: 'decision-receipt'; receipt: Receipt } & DecisionScope)
  | ({ type: 'decision-resume'; attemptId: string } & DecisionScope)
  | ({ type: 'decision-site-select'; selection: SiteSelection } & DecisionScope)
  | ({ type: 'decision-site-result'; result: BoundaryResult } & DecisionScope)

export type SiteSelectionAction = { type: 'select'; target: BoundaryKind } |
  { type: 'result'; attemptId: string; outcome: 'confirmed' | 'invalid' | 'failed' | 'cancelled' | 'expired' }

export type DecisionRecord = {
  request: DecisionRequest
  submission?: Submission
  receipt?: Receipt
  resumed?: boolean
  site?: SiteBoundaries
}

export type DecisionDraft = { text?: string; selected?: string[]; picking?: boolean }

export function decisionPending(record: DecisionRecord) {
  return record.receipt?.status !== 'accepted'
}

export function decisionSubmitting(record: DecisionRecord) {
  return Boolean(record.submission && !record.receipt)
}

export function matchesAnswer(request: DecisionRequest, answer: DecisionAnswer): boolean {
  switch (request.kind) {
    case 'choice':
      return (answer.kind === 'choice' && request.options.some(option => option.id === answer.optionId)) ||
        (answer.kind === 'text' && Boolean(answer.value.trim()))
    case 'input':
      return answer.kind === 'text' && Boolean(answer.value.trim())
    case 'multi-select':
      return answer.kind === 'multi-select' && answer.optionIds.length > 0 &&
        new Set(answer.optionIds).size === answer.optionIds.length &&
        answer.optionIds.every(id => request.options.some(option => option.id === id))
    case 'approval':
      return answer.kind === 'approval'
    case 'rhino-action':
      return answer.kind === 'rhino-action' && answer.action === request.action
  }
}
