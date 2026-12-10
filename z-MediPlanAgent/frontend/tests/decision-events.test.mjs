import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applyEvent, createTurn } from '../src/features/chat/runEvents.ts'

const scope = { turnId: '0', decisionId: 'area', taskId: 'planning' }
const request = {
  id: 'area', taskId: 'planning', agentId: 'analyst',
  kind: 'input', question: '本轮建筑面积？', label: '建筑面积',
}
const next = (turn, event) => applyEvent(turn, event, 10)
const initial = () => next(createTurn('0', { text: '设计一座门诊', attachments: [] }, 0),
  { type: 'decision-request', turnId: '0', request })
const submit = (attemptId, value) => ({
  type: 'decision-submit', ...scope, attemptId, answer: { kind: 'text', value },
})
const result = receipt => ({ type: 'decision-receipt', ...scope, receipt })
const resume = attemptId => ({ type: 'decision-resume', ...scope, attemptId })

test('accepts only the in-flight attempt for the matching turn and task, and resumes once', () => {
  const turn = initial()
  assert.equal(next(turn, { type: 'decision-request', turnId: '0', request }), turn)
  const sent = next(turn, submit('first', '3000'))
  const accepted = result({ status: 'accepted', attemptId: 'first', summary: '3,000 ㎡' })
  assert.equal(next(sent, submit('dup', '3200')), sent)
  assert.equal(next(sent, { ...accepted, turnId: '1' }), sent)
  assert.equal(next(sent, { ...accepted, taskId: 'another-task' }), sent)
  assert.equal(next(sent, resume('first')), sent)
  const recorded = next(sent, accepted)
  assert.deepEqual(recorded.blocks.map(block => block.summary), ['3,000 ㎡'])
  assert.equal(next(recorded, accepted), recorded)
  assert.equal(next(recorded, resume('dup')), recorded)
  const resumed = next(recorded, resume('first'))
  assert.equal(resumed.decisions.get('area').resumed, true)
  assert.equal(next(resumed, resume('first')), resumed)
})

test('a failed or cancelled attempt leaves the decision open and its late receipt cannot replace a retry', () => {
  for (const status of ['rejected', 'failed', 'cancelled', 'expired']) {
    const sent = next(initial(), submit('first', '10'))
    const failure = next(sent, result({ status, attemptId: 'first', message: '请重试' }))
    assert.equal(failure.decisions.get('area').receipt.status, status)
    assert.equal(failure.blocks.length, 0)
    assert.equal(next(failure, submit('first', '3000')), failure)
    const retry = next(failure, submit('second', '3000'))
    assert.equal(next(retry, result({ status: 'accepted', attemptId: 'first', summary: '过时的答复' })), retry)
    const stopped = next(retry, { type: 'status', status: 'stopped' })
    assert.equal(next(stopped, result({ status: 'accepted', attemptId: 'second', summary: '迟到的答复' })), stopped)
  }
})

test('site selection cannot be answered with text or a different action', () => {
  const turn = next(initial(), { type: 'decision-request', turnId: '0', request: {
    ...request, id: 'site', kind: 'rhino-action', action: 'redline',
  } })
  const attempt = { ...submit('site-attempt', '由智能体决定'), decisionId: 'site' }
  assert.equal(next(turn, attempt), turn)
  assert.equal(next(turn, { ...attempt, answer: { kind: 'rhino-action', action: 'setback', selection: 'closed' } }), turn)
})

test('site confirmation requires the current redline and setback from matched selection attempts', () => {
  const siteScope = { ...scope, decisionId: 'site' }
  const turn = next(initial(), { type: 'decision-request', turnId: '0', request: {
    ...request, id: 'site', kind: 'rhino-action', action: 'site-boundaries',
  } })
  const select = (target, attemptId) => ({ type: 'decision-site-select', ...siteScope, selection: { target, attemptId } })
  const result = (target, attemptId, redlineId) => ({
    type: 'decision-site-result', ...siteScope, result: {
      target, attemptId, redlineId, status: 'confirmed',
      geometry: { id: attemptId, points: [[0, 0], [2, 0], [0, 2]], area: 2, closed: true },
    },
  })
  const finish = { ...siteScope, type: 'decision-submit', attemptId: 'answer',
    answer: { kind: 'rhino-action', action: 'site-boundaries', redlineId: 'red-1', setbackId: 'set-1' } }
  assert.equal(next(turn, select('setback', 'set-1')), turn)
  assert.equal(next(turn, finish), turn)
  const pending = next(turn, select('redline', 'red-1'))
  assert.equal(next(pending, result('redline', 'old')), pending)
  const both = [result('redline', 'red-1'), select('setback', 'set-1'), result('setback', 'set-1', 'red-1')].reduce(next, pending)
  assert.equal(next(both, finish).decisions.get('site').submission?.attemptId, 'answer')
  const replace = next(both, select('redline', 'red-2'))
  assert.equal(next(replace, finish), replace)
  const replaced = next(replace, result('redline', 'red-2'))
  assert.equal(replaced.decisions.get('site').site.setback.status, 'stale')
  assert.equal(next(replaced, finish), replaced)
  const newSetback = next(replaced, select('setback', 'set-2'))
  const wrongRedline = next(newSetback, result('setback', 'set-2', 'red-1'))
  assert.equal(wrongRedline.decisions.get('site').site.setback.status, 'invalid')
})
