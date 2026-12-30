import type { Receipt } from '../../contracts/intake'
import type { CrewAgent, CrewHandoff } from '../crew/crew-shared'
import type { ToolCall } from '../execution/tool-call'
import type { AnswerBlock, AnswerEvent } from '../answer/answer-types'
import { applyDecisionEvent } from '../decision/decision-events.ts'
import type { DecisionBatch, DecisionEvent } from '../decision/decision-types'

export type Message = { text: string; attachments: string[] }

export type RunEvent =
  | AnswerEvent
  | DecisionEvent
  | { type: 'status'; status: 'running' | 'paused' | 'waiting' | 'done' | 'failed' | 'stopped'; label?: string }
  | { type: 'thinking'; label: string }
  | { type: 'text'; id: string; delta: string }
  | { type: 'crew'; label: string }
  | { type: 'agent'; agent: Omit<CrewAgent, 'children' | 'toolId' | 'toolIcon'>; parent?: string }
  | { type: 'handoff'; handoff: CrewHandoff }
  | { type: 'tool'; tool: ToolCall }

type StreamText = { kind: 'text'; id: string; stream: string; text: string }
type Tools = { kind: 'tools'; id: string; callIds: string[] }
type Collaboration = { kind: 'crew'; id: 'crew' }
type CrewNode = { agent: CrewAgent; parent?: string }
export type DecisionBlock = {
  kind: 'decision'
  id: string
  items: { id: string; question: string; summary: string }[]
}

export type Turn = {
  id: string
  message: Message
  receipt?: Receipt
  started: number
  ended?: number
  status: Extract<RunEvent, { type: 'status' }>['status']
  statusLabel?: string
  thinking: string
  streaming?: string
  crewLabel: string
  nodes: CrewNode[]
  tools: ReadonlyMap<string, ToolCall>
  handoffs: CrewHandoff[]
  decisionBatch?: DecisionBatch
  blocks: (StreamText | Tools | Collaboration | AnswerBlock | DecisionBlock)[]
}

export function createTurn(id: string, message: Message, now: number): Turn {
  return { id, message, started: now, status: 'running', thinking: '正在思考', crewLabel: '',
    nodes: [], tools: new Map(), handoffs: [], blocks: [] }
}

export function isTerminal(status: Turn['status']) {
  return status === 'done' || status === 'failed' || status === 'stopped'
}

export function applyEvent(turn: Turn, event: RunEvent, now: number): Turn {
  if (isTerminal(turn.status)) return turn
  const last = turn.blocks.at(-1)
  switch (event.type) {
    case 'decision-request':
    case 'decision-draft':
    case 'decision-batch-ready':
    case 'decision-batch-submit':
    case 'decision-batch-receipt':
    case 'decision-batch-resume':
    case 'decision-site-select':
    case 'decision-site-result':
      return applyDecisionEvent(turn, event)
    case 'status': {
      const terminal = isTerminal(event.status)
      const finishStatus: 'failed' | 'stopped' = event.status === 'failed' ? 'failed' : 'stopped'
      const nodes = terminal && event.status !== 'done' ? turn.nodes.map(node => {
        if (!['active', 'paused', 'waiting', 'dispatched', 'received'].includes(node.agent.status)) return node
        return { ...node, agent: { ...node.agent, status: finishStatus } }
      }) : turn.nodes
      const tools = terminal ? new Map([...turn.tools].map(([id, call]) => [
        id, call.status === 'running' ? { ...call, status: 'cancelled' as const } : call,
      ])) : turn.tools
      return { ...turn, nodes, tools, status: event.status, statusLabel: event.label,
        thinking: '', streaming: undefined, ended: terminal ? now : undefined }
    }
    case 'thinking':
      return { ...turn, thinking: event.label, streaming: undefined }
    case 'text': {
      const block = last?.kind === 'text' && last.stream === event.id
        ? { ...last, text: last.text + event.delta } : undefined
      const blockId = block?.id ?? `${event.id}-${turn.blocks.length}`
      return { ...turn, thinking: '', streaming: blockId,
        blocks: block ? [...turn.blocks.slice(0, -1), block] :
          [...turn.blocks, { kind: 'text', id: blockId, stream: event.id, text: event.delta }] }
    }
    case 'answer-delta':
    case 'answer-sources':
    case 'answer-topology':
    case 'answer-suggestions': {
      const id = `answer:${event.replyId}`
      const previous = turn.blocks.find((block): block is AnswerBlock => block.kind === 'answer' && block.id === id)
      const answer: AnswerBlock = previous ?? { kind: 'answer', id, text: '', sources: [], suggestions: [] }
      const next = event.type === 'answer-delta' ? { ...answer, text: answer.text + event.delta } :
        event.type === 'answer-sources' ? { ...answer, sources: [...new Map(
          [...answer.sources, ...event.sources].map(source => [source.id, source]),
        ).values()] } : event.type === 'answer-topology' ? { ...answer, topology: event.topology } :
        { ...answer, suggestions: event.suggestions }
      const fields = event.type === 'answer-delta' ? { thinking: '', streaming: id } :
        event.type === 'answer-topology' && turn.streaming === id ? { streaming: undefined } : {}
      return { ...turn, ...fields,
        blocks: previous ? turn.blocks.map(block => block === previous ? next : block) : [...turn.blocks, next] }
    }
    case 'crew':
      return { ...turn, streaming: undefined, crewLabel: event.label,
        blocks: turn.crewLabel ? turn.blocks : [...turn.blocks, { kind: 'crew', id: 'crew' }] }
    case 'agent': {
      const index = turn.nodes.findIndex(node => node.agent.id === event.agent.id)
      const node = { agent: event.agent, parent: event.parent ?? turn.nodes[index]?.parent }
      return { ...turn, nodes: index < 0 ? [...turn.nodes, node] :
        turn.nodes.map((current, i) => i === index ? node : current) }
    }
    case 'handoff':
      return { ...turn, handoffs: turn.handoffs.some(handoff => handoff.id === event.handoff.id)
        ? turn.handoffs : [...turn.handoffs, event.handoff] }
    case 'tool': {
      const tool = event.tool
      const existing = turn.tools.get(tool.id)
      if (existing && (existing.agentId !== tool.agentId ||
        (existing.status !== 'running' && existing.status !== tool.status))) return turn
      const tools = new Map(turn.tools).set(tool.id, tool)
      if (existing) return { ...turn, tools }
      const blocks = last?.kind === 'tools'
        ? [...turn.blocks.slice(0, -1), { ...last, callIds: [...last.callIds, tool.id] }]
        : [...turn.blocks, { kind: 'tools' as const, id: tool.id, callIds: [tool.id] }]
      return { ...turn, tools, blocks, streaming: undefined, thinking: '' }
    }
  }
}
