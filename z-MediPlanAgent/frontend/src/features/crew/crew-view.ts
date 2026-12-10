import type { Turn } from '../chat/runEvents'
import type { ToolCall } from '../execution/tool-call'
import { toolVisual } from '../execution/tool-registry'
import type { CrewAgent, CrewHandoff, CrewStatus } from './crew-shared'
import type { DecisionRequest } from '../decision/decision-types'

const crewAgentId = (id: string) => `agent:${encodeURIComponent(id)}`

export function crewHandoffs(handoffs: CrewHandoff[]): CrewHandoff[] {
  return handoffs.map(handoff => ({ ...handoff, from: crewAgentId(handoff.from), to: crewAgentId(handoff.to) }))
}

const crewToolStatus: Record<ToolCall['status'], CrewStatus> = {
  running: 'active', done: 'done', failed: 'failed', cancelled: 'cancelled',
}

export function crewRoot(nodes: Turn['nodes'], tools: Turn['tools'], waiting: ReadonlyMap<string, DecisionRequest>): CrewAgent | undefined {
  const root = nodes.find(node => !node.parent)
  if (!root) return
  const toolsByAgent = new Map<string, ToolCall[]>()
  for (const call of tools.values()) {
    const owned = toolsByAgent.get(call.agentId)
    if (owned) owned.push(call)
    else toolsByAgent.set(call.agentId, [call])
  }
  function branch(node: Turn['nodes'][number], path: Set<string>): CrewAgent {
    const agent = node.agent
    const decision = waiting.get(agent.id)
    const next = new Set(path).add(agent.id)
    const children = nodes.filter(child => child.parent === agent.id && !next.has(child.agent.id))
      .map(child => branch(child, next))
    for (const call of toolsByAgent.get(agent.id) ?? []) {
      const { label, icon } = toolVisual(call)
      children.push({ id: `tool:${encodeURIComponent(call.id)}`, toolId: call.id,
        name: label, toolIcon: icon, status: decision && call.status === 'running' ? 'waiting' : crewToolStatus[call.status], color: agent.color,
        activity: call.result ?? call.error })
    }
    return { ...agent, id: crewAgentId(agent.id), children,
      ...(decision && { status: 'waiting', activity: decision.question, decisionId: decision.id }) }
  }
  return branch(root, new Set())
}
