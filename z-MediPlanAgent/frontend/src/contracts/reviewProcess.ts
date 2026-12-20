import type { Finding, ReviewPair, ReviewScene } from './review'

export type Change = {
  issue_id: string; suggested_agent: 'layout' | 'topology'; code: 'staff_wait' | 'clean_soiled_contact'
  evidence: Pick<Finding, 'routeIds' | 'roomIds' | 'bounds' | 'geometry'> & {
    finding: string; sceneId: string; planId: string; targets: string[]; doorIds: string[]
    goal: string; request: string
  }
}
export type Edit =
  | { kind: 'access'; hall: string; rooms: string[]; aisle: string; width: number; junction: number }
  | { kind: 'service'; rail: string; waste: string; exit: string; order: string[] }
export type Trial = {
  index: number; width: number; trim: number; selected: boolean; ok: boolean
  issues: string[]; objectives?: ReviewScene['metrics']; patientM?: number
  through?: { target: string; rooms: string[]; doors: string[] }[]
}
export type Run = {
  key: string; name: string; seed: number; pair: ReviewPair; requests: Change[]; pending: Change[]
  steps: { part: string; host: string; rooms: string[] }[]; edits: Edit[]; trials: Trial[]
  recheck: {
    before: string; after: string; status: 'remaining' | 'resolved'; new: string[]; open: number
    checks: { issueId: string; before: string; after: string | null; status: 'resolved' | 'open'; routeIds: string[] }[]
  }
  flows: [ReviewScene['flows'], ReviewScene['flows']]
  receipts: { agent: string; tool: string; key: string; revision: number }[]
}
export type ReviewProcess = { schema: 'mediplan.review-process/1'; cases: Run[] }

export function loadProcess(data: ReviewProcess) {
  if (data.schema !== 'mediplan.review-process/1' || !data.cases.length) throw Error('Invalid process')
  for (const run of data.cases) {
    const { before, after } = run.pair
    if (run.pair.schema !== 'mediplan.review/1' || before.briefId !== after.briefId ||
        JSON.stringify(before.frame) !== JSON.stringify(after.frame) ||
        before.sceneId !== run.recheck.before || after.sceneId !== run.recheck.after ||
        run.recheck.open !== run.pending.length || run.requests.length !== run.recheck.checks.length ||
        run.requests.some(q => q.evidence.sceneId !== before.sceneId ||
          !run.recheck.checks.some(c => c.issueId === q.issue_id && c.before === q.evidence.finding))) {
      throw Error('Mismatched review')
    }
  }
  return data.cases
}
