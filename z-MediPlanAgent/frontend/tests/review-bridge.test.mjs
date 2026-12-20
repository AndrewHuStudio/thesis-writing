import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { currentReview, relatedIssues } from '../src/bridge/review.ts'

const pair = JSON.parse(readFileSync(new URL('../../contracts/examples/review.json', import.meta.url)))
const scope = {
  turnId: 'turn-1', taskId: 'task-3', revision: 2, sceneId: pair.before.sceneId,
  documentId: 'doc-2', redlineId: 'redline-2', setbackId: 'setback-1',
}

test('new metrics and geometry must arrive in the same, newer review snapshot', () => {
  const next = { ...scope, type: 'review-snapshot', revision: 3, scene: pair.after, sceneId: pair.after.sceneId }
  assert(currentReview(scope, next))
  assert(!currentReview(scope, { ...next, revision: 2 }))
  assert(!currentReview(scope, { ...next, sceneId: pair.before.sceneId }))
  for (const field of ['turnId', 'taskId', 'documentId', 'redlineId', 'setbackId']) {
    assert(!currentReview(scope, { ...next, [field]: 'other' }))
  }
})

test('an out-of-order receipt cannot confirm a newer focus or a different plan', () => {
  const receipt = { ...scope, type: 'review-receipt', attemptId: 'focus-1', status: 'accepted' }
  assert(currentReview(scope, receipt, 'focus-1'))
  assert(!currentReview(scope, receipt, 'focus-2'))
  assert(!currentReview(scope, { ...receipt, sceneId: pair.after.sceneId }, 'focus-1'))
})

test('model picks resolve to room and route evidence within their scene', () => {
  const selection = { ...scope, type: 'review-selection', roomIds: ['brief:R001:1'], routeIds: [], objectIds: [] }
  assert(currentReview(scope, selection))
  assert(!currentReview(scope, { ...selection, revision: 1 }))
  const found = relatedIssues(pair.before, selection.roomIds, selection.routeIds)
  assert.deepEqual(found.map(i => i.code), ['staff_wait', 'staff_wait'])
  const [crossing] = relatedIssues(pair.after, [], ['waste/1'])
  assert.equal(crossing.code, 'clean_soiled_contact')
  assert.equal(crossing.geometry.length, 2)
  assert.deepEqual(relatedIssues(pair.after, ['not-a-room'], []), [])
})
