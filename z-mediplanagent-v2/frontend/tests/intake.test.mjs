import { test } from 'node:test'
import assert from 'node:assert/strict'
import { addSources, limits, issueFor } from '../src/contracts/intake.ts'
import { inspectLocal } from '../src/bridge/local.ts'

const files = (...names) => names.map((name, i) => new File(['abc' + i], name))

test('DXF, Word and multiple PDF attachments stay independent and editable', () => {
  const sources = addSources([], files('a.PDF', 'a.PDF'))
  assert.deepEqual(sources.map(s => s.role), ['brief', 'site'])
  assert.notEqual(sources[0].id, sources[1].id)
  const pair = addSources([], files('site.dxf', 'brief.docx', 'ref.pdf'))
  assert.deepEqual(pair.map(s => s.role), ['site', 'brief', 'reference'])
  assert.equal(addSources([], files('p.pdf'), 'site')[0].role, 'site')
  assert.equal(addSources([], files('brief.doc'))[0].role, 'brief')
  assert.equal(addSources([], files('p.pdf'), 'reference')[0].role, 'reference')
})

test('rejects unknown, empty and oversize files before upload', () => {
  assert.ok(issueFor({ name: 'brief.pdf.exe', size: 10 }))
  assert.ok(issueFor({ name: 'blank.pdf', size: 0 }))
  assert.ok(issueFor({ name: 'huge.dxf', size: limits.dxf + 1 }))
  assert.equal(issueFor({ name: 'ok.DXF', size: 120 }), undefined)
})

test('actually transfers both files, prompt and roles, refuses malformed responses', async t => {
  const input = { text: '需求原文', sources: addSources([], files('a.pdf', 'a.pdf')) }
  let calls = 0
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls++
    assert.equal(options.body.get('text'), input.text)
    assert.equal(await options.body.get('brief').text(), 'abc0')
    assert.equal(await options.body.get('site').text(), 'abc1')
    return Response.json({ items: [], check: { state: 'checked', detail: 'bad' } })
  })
  await assert.rejects(inspectLocal(input, new AbortController().signal), /回执/)
  assert.equal(calls, 1)
})
