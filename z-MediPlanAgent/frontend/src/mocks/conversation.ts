import { outpatientStudy } from './design-study'
import type { RunEvent, Turn } from '../features/chat/runEvents'
import type { ToolCall } from '../features/execution/tool-call'
import { toolVisual } from '../features/execution/tool-registry'
import type { ToolKey } from '../features/execution/tool-registry'
import type { CrewStatus } from '../features/crew/crew-shared'
import { decisionStudyRequests, decisionStudyReport } from './decision-study'
import type { DecisionRequest } from '../features/decision/decision-types'

const roles = {
  Lead: ['#3676cc', '协调设计委派与成果交接'],
  Analyst: ['#9259ca', '梳理门诊功能需求与面积'],
  Topology: ['#1689a2', '推导空间邻接关系与流线'],
  Reviewer: ['#32835c', '复核面积、流线及设计约束'],
}
type Role = keyof typeof roles
const invocationId = (role: Role) => `invoke-${role.toLowerCase()}-1`
export type MockStep = { delay: number; event: RunEvent | ((turn: Turn) => RunEvent) } |
  { waitForBatch: string }

export function mockConversation(turnId: string): MockStep[] {
  const steps: MockStep[] = []
  let serial = 0
  const push = (event: RunEvent, delay = 120) => steps.push({ delay, event })
  const say = (text: string) => {
    const id = `reply-${++serial}`
    for (const delta of text.match(/[^]{1,4}/gu) ?? []) push({ type: 'text', id, delta }, 39)
  }
  const agent = (name: Role, status: CrewStatus, activity: string, context: number) =>
    push({ type: 'agent', parent: name === 'Lead' ? undefined : invocationId('Lead'),
      agent: { id: invocationId(name), name, color: roles[name][0], task: roles[name][1], status, activity,
        context, contextLimit: 200_000, model: 'GPT-6.2' } })
  const handoff = (from: Role, to: Role, label: string) =>
    push({ type: 'handoff', handoff: { id: `handoff-${++serial}`, from: invocationId(from), to: invocationId(to), label } })
  const crew = (label: string) => push({ type: 'crew', label })
  const thinking = (label: string) => push({ type: 'thinking', label })
  const tool = (role: Role, key: ToolKey, result: string, options: {
    findings?: ToolCall['findings']
  } = {}) => {
    const call: ToolCall = { id: `tool-${++serial}`, agentId: invocationId(role), key, status: 'running' }
    push({ type: 'tool', tool: call })
    return (delay: number) => push({ type: 'tool', tool: { ...call, status: 'done',
      result, findings: options.findings, source: `Mock · ${toolVisual(call).label}样例` } }, delay)
  }
  const done = () => push({ type: 'status', status: 'done' }, 650)
  const batch = { turnId, batchId: 'outpatient-brief' }
  const ask = (request: DecisionRequest) => push({ type: 'decision-request', ...batch, request }, 90)
  const waitFor = (requests: DecisionRequest[]) => {
    push({ type: 'status', status: 'waiting', label: '等待确认门诊设计条件' })
    push({ type: 'decision-batch-ready', ...batch, decisionIds: requests.map(request => request.id) })
    steps.push({ waitForBatch: batch.batchId })
    push({ type: 'status', status: 'running' })
  }

  say(outpatientStudy.intro)
  crew('正在协调门诊需求与资料研究')
  agent('Lead', 'active', '协调策划与拓扑验证', .12)
  agent('Analyst', 'active', '整理门诊知识和案例', .08)
  handoff('Lead', 'Analyst', '委派需求策划')
  const standards = tool('Analyst', 'retrieve_standards', '命中门诊部用房条文的演示记录。', {
    findings: outpatientStudy.sources.filter(source => source.kind === 'standard'),
  })
  const cases = tool('Analyst', 'recommend_cases', '返回四个公开案例的演示记录。', {
    findings: outpatientStudy.sources.filter(source => source.kind === 'case'),
  })
  thinking('正在核对本地规范和公开案例')
  standards(1650)
  cases(1050)
  say('案例与规范的初步梳理已完成。有几项设计条件需要你确认，审查可以先核对案例中的公共流线。')
  agent('Topology', 'active', '整理用地边界与空间组织条件', .15)
  agent('Reviewer', 'active', '并行核对公共流线', .08)
  handoff('Lead', 'Reviewer', '委派公共流线复核')
  const review = tool('Reviewer', 'analyze_circulation', '演示复核候诊、取药与公共通道的交叉位置。')
  decisionStudyRequests.slice(0, -1).forEach(ask)
  review(2450)
  ask(decisionStudyRequests[4])
  agent('Lead', 'waiting', '等待设计条件确认后汇总', .16)
  waitFor(decisionStudyRequests)
  agent('Lead', 'active', '汇总已确认的设计条件', .26)
  thinking('正在据已确认条件组织门诊空间')
  handoff('Analyst', 'Topology', '交接已确认的门诊需求')
  agent('Analyst', 'done', '交接确认后的功能及面积条件', .48)
  const topology = tool('Topology', 'design_topology', '依据确认的功能和用地条件，整理本轮概念组织及待复核关系。')
  topology(1350)
  agent('Topology', 'done', '交接概念组织意见', .39)
  handoff('Topology', 'Reviewer', '移交概念组织意见供复核')
  const verify = tool('Reviewer', 'review_constraints', '已整理需在后续平面中实测的面积和流线条件。')
  verify(950)
  agent('Reviewer', 'done', '提交复核范围与待核对条件', .31)
  agent('Lead', 'done', '汇总门诊组织与复核要点', .43)
  const replyId = 'decision-study'
  push({ type: 'answer-sources', replyId, sources: outpatientStudy.sources })
  steps.push({ delay: 280, event: turn => ({ type: 'answer-delta', replyId, delta: decisionStudyReport(turn) }) })
  push({ type: 'answer-topology', replyId, topology: outpatientStudy.topology }, 280)
  done()
  return steps
}
