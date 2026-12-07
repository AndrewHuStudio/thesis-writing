import type { CrewAgent, CrewHandoff } from '../crew/crew-shared'

export type Message = { text: string; attachments: string[] }

export type ToolCall = {
  id: string
  agent: string
  name: string
  status: 'running' | 'done' | 'failed' | 'stopped'
  result?: string
  source?: string
  error?: string
}

export type RunEvent =
  | { type: 'status'; status: 'running' | 'paused' | 'waiting' | 'done' | 'failed' | 'stopped'; label?: string }
  | { type: 'thinking'; label: string }
  | { type: 'text'; id: string; delta: string }
  | { type: 'crew'; label: string }
  | { type: 'agent'; agent: Omit<CrewAgent, 'children'>; parent?: string }
  | { type: 'handoff'; handoff: CrewHandoff }
  | { type: 'tool'; tool: ToolCall }

type StreamText = { kind: 'text'; id: string; stream: string; text: string }
type Tools = { kind: 'tools'; id: string; calls: ToolCall[] }
type Collaboration = { kind: 'crew'; id: 'crew' }
type CrewNode = { agent: CrewAgent; parent?: string }

export type Turn = {
  id: string
  message: Message
  started: number
  ended?: number
  status: Extract<RunEvent, { type: 'status' }>['status']
  statusLabel?: string
  thinking: string
  streaming?: string
  crewLabel: string
  nodes: CrewNode[]
  handoffs: CrewHandoff[]
  blocks: (StreamText | Tools | Collaboration)[]
}

export function createTurn(id: string, message: Message, now: number): Turn {
  return { id, message, started: now, status: 'running', thinking: '正在思考', crewLabel: '',
    nodes: [], handoffs: [], blocks: [] }
}

export function isTerminal(status: Turn['status']) {
  return status === 'done' || status === 'failed' || status === 'stopped'
}

export function applyEvent(turn: Turn, event: RunEvent, now: number): Turn {
  if (isTerminal(turn.status)) return turn
  const last = turn.blocks.at(-1)
  switch (event.type) {
    case 'status': {
      const terminal = isTerminal(event.status)
      const finishStatus: 'failed' | 'stopped' = event.status === 'failed' ? 'failed' : 'stopped'
      const nodes = terminal && event.status !== 'done' ? turn.nodes.map(node => {
        if (!['active', 'paused', 'waiting', 'dispatched', 'received'].includes(node.agent.status)) return node
        return { ...node, agent: { ...node.agent, status: finishStatus } }
      }) : turn.nodes
      const blocks = terminal ? turn.blocks.map(block => block.kind !== 'tools' ? block : {
        ...block, calls: block.calls.map(call => call.status !== 'running' ? call : {
          ...call, status: finishStatus,
        }),
      }) : turn.blocks
      return { ...turn, nodes, blocks, status: event.status, statusLabel: event.label,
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
      const existing = turn.blocks.some(block => block.kind === 'tools' && block.calls.some(call => call.id === tool.id))
      if (existing) return { ...turn, blocks: turn.blocks.map(block => block.kind !== 'tools' ? block :
        { ...block, calls: block.calls.map(call => call.id === tool.id ? tool : call) }) }
      const blocks = last?.kind === 'tools'
        ? [...turn.blocks.slice(0, -1), { ...last, calls: [...last.calls, tool] }]
        : [...turn.blocks, { kind: 'tools' as const, id: tool.id, calls: [tool] }]
      return { ...turn, blocks, streaming: undefined, thinking: '' }
    }
  }
}

export function crewRoot(nodes: Turn['nodes']): CrewAgent | undefined {
  const root = nodes.find(node => !node.parent)
  if (!root) return
  function branch(node: CrewNode, path: Set<string>): CrewAgent {
    const next = new Set(path).add(node.agent.id)
    return { ...node.agent,
      children: nodes.filter(child => child.parent === node.agent.id && !next.has(child.agent.id))
        .map(child => branch(child, next)) }
  }
  return branch(root, new Set())
}
