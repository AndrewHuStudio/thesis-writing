import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applyEvent, createTurn } from '../src/features/chat/runEvents.ts'
import { batchAnswers, draftAnswer } from '../src/features/decision/decision-batch.ts'

const scope = { turnId: '0', batchId: 'outpatient' }
const base = () => createTurn('0', { text: '门诊设计', attachments: [] }, 0)
const next = (turn, event) => applyEvent(turn, { ...scope, ...event }, 10)
const ask = (request) => ({ type: 'decision-request', request: { taskId: 'planning', agentId: 'analyst', question: request.id, ...request } })
const input = ask({ id: 'area', kind: 'input', label: '面积', inputMode: 'decimal' })
const multi = ask({ id: 'functions', kind: 'multi-select', allowCustom: true, options: [{ id: 'exam', label: '检验' }] })
const ready = (...decisionIds) => ({ type: 'decision-batch-ready', decisionIds })
const draft = (decisionId, value) => ({ type: 'decision-draft', decisionId, taskId: 'planning', draft: value })
const submit = (attemptId) => ({ type: 'decision-batch-submit', attemptId })
const receipt = (attemptId, data) => ({ type: 'decision-batch-receipt', receipt: { attemptId, ...data } })
const accepted = (attemptId, ...ids) => receipt(attemptId, { status: 'accepted', results: ids.map(decisionId => ({ decisionId, summary: decisionId })) })
const resume = (attemptId) => ({ type: 'decision-batch-resume', attemptId })

test('drafts remain ordered through append and only an explicitly ready batch becomes submittable', () => {
  const started = [input, draft('area', { text: '3000' })].reduce(next, base())
  assert.equal(next(started, submit('too-early')), started)
  const appended = next(started, multi)
  assert.equal(next(appended, ready('area')), appended)
  assert.equal(next(appended, input), appended)
  const sealed = next(appended, ready('area', 'functions'))
  assert.equal(next(sealed, submit('missing')), sealed)
  const edited = next(sealed, draft('functions', { selected: ['exam'], text: '老年评估' }))
  assert.equal(edited.blocks.length, 0)
  assert.deepEqual(batchAnswers(edited.decisionBatch).map(item => item.answer), [
    { kind: 'text', value: '3000' }, { kind: 'multi-select', optionIds: ['exam'], text: '老年评估' },
  ])
})

test('partial or stale receipts cannot accept a batch and resume requires its accepted attempt', () => {
  const sent = [input, multi, ready('area', 'functions'), draft('area', { text: '3400' }),
    draft('functions', { text: '老年评估' }), submit('attempt')].reduce(next, base())
  assert.equal(next(sent, draft('area', { text: '3500' })), sent)
  assert.equal(next(sent, resume('attempt')), sent)
  assert.equal(next(sent, accepted('attempt', 'area')), sent)
  assert.equal(next(sent, accepted('old', 'area', 'functions')), sent)
  assert.equal(next(sent, { ...accepted('attempt', 'area', 'functions'), batchId: 'other' }), sent)
  assert.equal(next(sent, { ...accepted('attempt', 'area', 'functions'), turnId: 'other' }), sent)
  const resolved = next(sent, accepted('attempt', 'functions', 'area'))
  assert.equal(resolved.decisionBatch.resumed, undefined)
  assert.equal(resolved.blocks.length, 1)
  assert.deepEqual(resolved.blocks[0].items.map(item => item.summary), ['area', 'functions'])
  assert.equal(next(resolved, resume('wrong')), resolved)
  assert.equal(next(resolved, resume('attempt')).decisionBatch.resumed, true)
})

test('rejection preserves drafts, marks the invalid decision and expires only the matching attempt', () => {
  const sent = [input, ready('area'), draft('area', { text: '500' }), submit('first')].reduce(next, base())
  const rejected = next(sent, receipt('first', { status: 'rejected', decisionId: 'area', message: '面积超限' }))
  assert.equal(rejected.decisionBatch.records.get('area').draft.text, '500')
  assert.equal(rejected.decisionBatch.records.get('area').issue, '面积超限')
  assert.equal(next(rejected, submit('unfixed')), rejected)
  const retry = [draft('area', { text: '3400' }), submit('second')].reduce(next, rejected)
  assert.equal(next(retry, receipt('first', { status: 'expired', message: '过期' })), retry)
  const expired = next(retry, receipt('second', { status: 'expired', message: '过期' }))
  const retried = next(expired, submit('third'))
  assert.equal(retried.decisionBatch.submission.attemptId, 'third')
  const stopped = next(retried, { type: 'status', status: 'stopped' })
  assert.equal(next(stopped, accepted('third', 'area')), stopped)
})

test('a newly added request invalidates readiness and any older submitted snapshot', () => {
  const pending = [input, ready('area'), draft('area', { text: '3400' }), submit('first')].reduce(next, base())
  const added = next(pending, multi)
  assert.equal(added.decisionBatch.ready, false)
  assert.equal(added.decisionBatch.records.get('area').draft.text, '3400')
  assert.equal(next(added, accepted('first', 'area')), added)
})

test('changed site geometry invalidates the setback and any linked entrance draft', () => {
  const site = ask({ id: 'site', kind: 'rhino-action', action: 'site-boundaries' })
  const entrance = ask({ id: 'entrance', kind: 'rhino-action', action: 'entrance', label: '入口', siteDecisionId: 'site' })
  const selection = (target, attemptId) => ({
    type: 'decision-site-select', decisionId: 'site', taskId: 'planning', selection: { target, attemptId },
  })
  const result = (target, attemptId, redlineId) => ({
    type: 'decision-site-result', decisionId: 'site', taskId: 'planning', result: {
      target, attemptId, redlineId, status: 'confirmed',
      geometry: { id: attemptId, points: [[0, 0], [2, 0], [0, 2]], area: 2, closed: true },
    },
  })
  const empty = [site, entrance, ready('site', 'entrance')].reduce(next, base())
  assert.equal(next(empty, selection('setback', 'set-1')), empty)
  const redSelection = next(empty, selection('redline', 'red-1'))
  assert.equal(next(redSelection, result('redline', 'old')), redSelection)
  const both = [result('redline', 'red-1'), selection('setback', 'set-1'), result('setback', 'set-1', 'red-1'),
    draft('entrance', { selection: 'point', site: { redlineId: 'red-1', setbackId: 'set-1' } })].reduce(next, redSelection)
  assert.equal(batchAnswers(both.decisionBatch).length, 2)
  const replacing = next(both, selection('redline', 'red-2'))
  assert.equal(batchAnswers(replacing.decisionBatch), undefined)
  const replaced = next(replacing, result('redline', 'red-2'))
  assert.equal(replaced.decisionBatch.records.get('site').site.setback.status, 'stale')
  assert.equal(replaced.decisionBatch.records.get('entrance').draft, undefined)
  const wrong = [selection('setback', 'set-2'), result('setback', 'set-2', 'red-1')].reduce(next, replaced)
  assert.equal(draftAnswer(wrong.decisionBatch.records.get('site'), wrong.decisionBatch), undefined)
})
