import { AgentCrew } from './agent-crew-clean'
import type { CrewAgent } from './crew-shared'

const profiles = {
  Lead: ['#3676cc', '协调委派与成果验收'],
  Analyst: ['#9259ca', '核算需求与房间配置'],
  Topology: ['#1689a2', '组织空间与医疗流线'],
  Layout: ['#32835c', '求解几何与房间布局'],
}
type Role = keyof typeof profiles

function idle(name: Role): CrewAgent {
  const [color, activity] = profiles[name]
  return { id: name, name, color, activity, status: 'idle' }
}

// Only display roles whose inputs were actually prepared. No simulated handoffs, tools or usage.
export function RolePreview({ roles }: { roles: string[] }) {
  if (!roles.includes('Lead')) return null
  const children = (Object.keys(profiles) as Role[]).filter(name => name !== 'Lead' && roles.includes(name))
  const root = { ...idle('Lead'), children: children.map(idle) }
  return <div className="intake-preview">
    <span>角色输入预览 · 尚未委派</span>
    <AgentCrew root={root} handoffs={[]} suspended renderToolReceipt={() => null} onDecision={() => {}} />
  </div>
}
