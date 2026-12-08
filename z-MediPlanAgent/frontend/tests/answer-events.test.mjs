import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applyEvent, createTurn } from '../src/features/chat/runEvents.ts'
import { referenceIds, remarkAnswerCitations } from '../src/features/answer/citation-markdown.ts'
import { sourceWebUrl } from '../src/features/answer/answer-types.ts'

const source = { id: 'case-1', title: '案例', kind: 'case' }
const message = { text: '案例研究', attachments: [] }
const next = (turn, event) => applyEvent(turn, event, 2)

test('groups sources, streaming body and follow-ups by reply ID within each turn', () => {
  const initial = createTurn('0', message, 0)
  const topology = { id: 'mock-topology', nodes: [{ id: 'entry', label: '主要入口', zone: 'circulation', level: 'entry' }], edges: [] }
  const events = [
    { type: 'answer-sources', replyId: 'a', sources: [source] },
    { type: 'answer-delta', replyId: 'a', delta: '内容 {{ci' },
    { type: 'answer-sources', replyId: 'a', sources: [{ ...source, location: '页码' }] },
    { type: 'answer-delta', replyId: 'a', delta: 'te:case-1}}' },
    { type: 'answer-delta', replyId: 'b', delta: '另一个回复' },
    { type: 'answer-topology', replyId: 'a', topology },
    { type: 'answer-suggestions', replyId: 'a', suggestions: [{ id: 'next', label: '细化设计', prompt: '请细化设计。' }] },
  ]
  const turn = events.reduce(next, initial)
  assert.deepEqual(turn.blocks.map(block => block.id), ['answer:a', 'answer:b'])
  assert.equal(turn.streaming, 'answer:b')
  assert.equal(turn.blocks[0].text, '内容 {{cite:case-1}}')
  assert.deepEqual(turn.blocks[0].sources, [{ ...source, location: '页码' }])
  assert.equal(turn.blocks[0].suggestions[0].prompt, '请细化设计。')
  assert.equal(turn.blocks[0].topology, topology)
  assert.equal(turn.blocks[1].topology, undefined)
  assert.deepEqual(turn.blocks[1].sources, [])
  assert.deepEqual(turn.blocks[1].suggestions, [])
  const later = next(createTurn('1', message, 3), events[1])
  assert.deepEqual(later.blocks[0].sources, [])
  assert.equal(later.blocks[0].topology, undefined)
  const stopped = next(turn, { type: 'status', status: 'stopped' })
  assert.equal(stopped.streaming, undefined)
  assert.equal(next(stopped, events[3]), stopped)
  assert.equal(next(stopped, { type: 'answer-topology', replyId: 'a', topology: { ...topology, id: 'late' } }), stopped)
})

test('accepts complete citations, deduplicates IDs and hides unfinished fragments', () => {
  const paragraph = { type: 'paragraph', children: [
    { type: 'text', value: '甲{{cite:case-1,case-1,std}} 乙{{cite:bad id}} 丙{{cite:later}' },
  ] }
  const tree = { type: 'root', children: [paragraph] }
  remarkAnswerCitations()(tree)
  assert.deepEqual(paragraph.children.filter(node => node.type === 'link').map(node => referenceIds(node.url)), [
    ['case-1', 'std'], [],
  ])
  assert.deepEqual(paragraph.children.filter(node => node.type === 'text').map(node => node.value), ['甲', ' 乙', ' 丙'])
})

test('only rewrites prose, including table cells, while preserving code and normal links', () => {
  const code = { type: 'code', value: '{{cite:raw}}' }
  const inlineCode = { type: 'inlineCode', value: '{{cite:raw}}' }
  const text = { type: 'text', value: '{{cite:raw}}' }
  const link = { type: 'link', url: 'https://example.com', children: [text] }
  const tableCell = { type: 'tableCell', children: [{ type: 'text', value: '{{cite:case-1}}' }] }
  remarkAnswerCitations()({ type: 'root', children: [code, inlineCode, link, tableCell] })
  assert.equal(code.value, text.value)
  assert.equal(inlineCode.value, text.value)
  assert.equal(link.children[0], text)
  assert.deepEqual(referenceIds(tableCell.children[0].url), ['case-1'])
  assert.equal(referenceIds(link.url), undefined)
  assert.equal(sourceWebUrl('file:///unavailable'), undefined)
  assert.equal(sourceWebUrl('javascript:alert(1)'), undefined)
  assert.equal(sourceWebUrl('https://example.com/page'), 'https://example.com/page')
})
