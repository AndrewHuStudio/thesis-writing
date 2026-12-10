import type { BoundaryKind, BoundaryResult, SiteBoundaries, SiteSelection } from './site-boundaries'

type Option = { id: string; label: string; description?: string; recommended?: boolean }
type RhinoAction = 'redline' | 'setback' | 'entrance'
export type SiteReference = { redlineId: string; setbackId: string }

export type DecisionRequest = {
  id: string
  taskId: string
  agentId: string
  question: string
  description?: string
  required?: boolean
} & (
  | { kind: 'choice'; options: Option[]; allowCustom?: boolean }
  | { kind: 'multi-select'; options: Option[]; allowCustom?: boolean }
  | { kind: 'input'; label: string; unit?: string; inputMode?: 'decimal' }
  | { kind: 'rhino-action'; action: RhinoAction; label: string; siteDecisionId?: string }
  | { kind: 'rhino-action'; action: 'site-boundaries' }
)

export type DecisionAnswer =
  | { kind: 'choice'; optionId: string }
  | { kind: 'text'; value: string }
  | { kind: 'multi-select'; optionIds: string[]; text?: string }
  | { kind: 'rhino-action'; action: RhinoAction; selection: string; site?: SiteReference }
  | ({ kind: 'rhino-action'; action: 'site-boundaries' } & SiteReference)

export type DecisionDraft = { text?: string; selected?: string[]; picking?: boolean; selection?: string; site?: SiteReference }
export type DecisionRecord = { request: DecisionRequest; draft?: DecisionDraft; site?: SiteBoundaries; issue?: string }

export type BatchScope = { turnId: string; batchId: string }
export type DecisionScope = BatchScope & { decisionId: string; taskId: string }
export type BatchSubmission = BatchScope & {
  attemptId: string
  answers: { decisionId: string; taskId: string; answer: DecisionAnswer }[]
}
export type BatchReceipt = { attemptId: string } & (
  | { status: 'accepted'; results: { decisionId: string; summary: string }[] }
  | { status: 'rejected' | 'failed' | 'cancelled' | 'expired'; message: string; decisionId?: string }
)
export type DecisionBatch = {
  id: string
  records: ReadonlyMap<string, DecisionRecord>
  ready: boolean
  submission?: BatchSubmission
  receipt?: BatchReceipt
  resumed?: boolean
}

export type DecisionEvent =
  | ({ type: 'decision-request'; request: DecisionRequest } & BatchScope)
  | ({ type: 'decision-batch-ready'; decisionIds: string[] } & BatchScope)
  | ({ type: 'decision-draft'; draft: DecisionDraft } & DecisionScope)
  | ({ type: 'decision-batch-submit'; attemptId: string } & BatchScope)
  | ({ type: 'decision-batch-receipt'; receipt: BatchReceipt } & BatchScope)
  | ({ type: 'decision-batch-resume'; attemptId: string } & BatchScope)
  | ({ type: 'decision-site-select'; selection: SiteSelection } & DecisionScope)
  | ({ type: 'decision-site-result'; result: BoundaryResult } & DecisionScope)

export type SiteSelectionAction = { type: 'select'; target: BoundaryKind } |
  { type: 'result'; attemptId: string; outcome: 'confirmed' | 'invalid' | 'failed' | 'cancelled' | 'expired' }