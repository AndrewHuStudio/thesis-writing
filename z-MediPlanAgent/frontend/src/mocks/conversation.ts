import type { RunEvent, ToolCall } from '../features/chat/runEvents'
import type { CrewStatus } from '../features/crew/crew-shared'

const roles = {
  Lead: ['#3676cc', '协调设计委派与成果交接'],
  Analyst: ['#9259ca', '梳理门诊功能需求与面积'],
  Topology: ['#1689a2', '推导空间邻接关系与流线'],
  Layout: ['#be742f', '将空间关系转译为平面几何'],
  Reviewer: ['#32835c', '复核面积、流线及设计约束'],
}
type Role = keyof typeof roles
type Step = { delay: number; event: RunEvent }

export function mockConversation(turnIndex: number): Step[] {
  const steps: Step[] = []
  let serial = 0
  const push = (event: RunEvent, delay = 120) => steps.push({ delay, event })
  const say = (text: string) => {
    const id = `reply-${++serial}`
    for (const delta of text.match(/[^]{1,4}/gu) ?? []) push({ type: 'text', id, delta }, 39)
  }
  const agent = (name: Role, status: CrewStatus, activity: string, context: number) =>
    push({ type: 'agent', parent: name === 'Lead' ? undefined : 'Lead',
      agent: { id: name, name, color: roles[name][0], task: roles[name][1], status, activity,
        context, contextLimit: 200_000, model: 'GPT-6.2' } })
  const handoff = (from: Role, to: Role, label: string) =>
    push({ type: 'handoff', handoff: { id: `handoff-${++serial}`, from, to, label } })
  const crew = (label: string) => push({ type: 'crew', label })
  const thinking = (label: string) => push({ type: 'thinking', label })
  const tool = (agent: Role, name: string, result: string, error?: string) => {
    const call: ToolCall = { id: `tool-${++serial}`, agent, name, status: 'running' }
    push({ type: 'tool', tool: call })
    return (delay = 1250) => push({ type: 'tool', tool: { ...call, status: error ? 'failed' : 'done',
      result, error, source: `Mock · ${name}样例` } }, delay)
  }
  const done = () => push({ type: 'status', status: 'done' }, 650)

  if (turnIndex % 2 === 1) {
    say('我会在本轮复核与当前条件相关的设计约束，并整理需要进一步确认的事项。')
    crew('正在复核设计约束')
    agent('Lead', 'active', '整理本轮核对范围', 0.09)
    agent('Reviewer', 'active', '核对流线与面积条件', 0.04)
    handoff('Lead', 'Reviewer', '委派专项复核')
    const check = tool('Reviewer', '复核设计约束', '已整理本轮待确认的设计条件。')
    thinking('正在核对设计条件')
    check()
    agent('Reviewer', 'done', '返回专项复核意见', 0.12)
    handoff('Reviewer', 'Lead', '提交专项复核意见')
    say('**本轮模拟复核已完成。** 正式复核时，需要结合功能清单、场地条件与最新平面资料逐项确认。')
    agent('Lead', 'done', '汇总本轮意见', 0.15)
    done()
    return steps
  }

  say('我会先梳理门诊功能需求，再组织空间关系与平面设计，并安排专业审查。')
  crew('正在协调需求分析')
  agent('Lead', 'active', '协调专业设计任务', 0.12)
  agent('Analyst', 'active', '梳理门诊功能需求', 0.08)
  handoff('Lead', 'Analyst', '委派需求分析')
  const codes = tool('Analyst', '检索医疗建筑规范', '汇总门诊分区与交通组织的待核对项。')
  const cases = tool('Analyst', '搜索建筑案例', '整理同类门诊项目的候诊与诊疗组织方式。')
  thinking('正在分析设计需求')
  codes(1600)
  cases(550)
  say('已梳理门诊功能配置。接下来会复核房间数量、面积及功能分区之间的关系。')
  const area = tool('Analyst', '计算空间面积', '完成房间面积汇总与分区核对。')
  const brief = tool('Analyst', '校验设计任务书', '完成模拟功能清单与任务书字段校验。')
  area(1700)
  brief(350)
  agent('Analyst', 'done', '完成门诊需求策划', 0.52)
  handoff('Analyst', 'Lead', '提交需求分析')
  say('需求策划阶段结束。接下来会组织候诊、诊疗和公共交通空间之间的连接。')
  crew('正在组织空间拓扑设计')
  agent('Topology', 'active', '推导空间拓扑与流线', 0.16)
  handoff('Lead', 'Topology', '委派空间拓扑设计')
  const prior = tool('Topology', '读取领域先验图', '读取候诊、诊疗与公共交通空间的关联样例。')
  const gcn = tool('Topology', '调用 GCN 推理', '本次调用超时，等待模拟重试。', '模拟推理服务超时')
  thinking('正在组织空间关系')
  prior()
  gcn(650)
  agent('Topology', 'paused', '等待推理重试', 0.22)
  push({ type: 'status', status: 'paused', label: '空间拓扑设计已暂停，等待模拟重试' })
  push({ type: 'status', status: 'running' }, 1900)
  agent('Topology', 'active', '重试候选关系推理', 0.24)
  say('空间关系推理的首次模拟调用超时，正在重试。推理结果将作为候选关系交由拓扑校验。')
  const retry = tool('Topology', '重试 GCN 推理', '返回候选连通关系。')
  const topology = tool('Topology', '校验空间拓扑关系', '核对候诊、诊疗与公共交通的主要连接。')
  retry()
  topology(450)
  agent('Topology', 'done', '完成空间关系分析', 0.36)
  handoff('Topology', 'Lead', '提交空间关系分析')
  say('空间关系已整理。平面推导和前置约束复核将并行进行，布局完成后再检查交通流线。')
  crew('正在组织平面设计与审查')
  agent('Lead', 'active', '协调平面设计与审查', 0.40)
  agent('Layout', 'active', '推导建筑平面', 0.13)
  agent('Reviewer', 'active', '复核前置设计约束', 0.12)
  handoff('Lead', 'Layout', '委派平面设计')
  handoff('Lead', 'Reviewer', '委派前置约束复核')
  const geometry = tool('Layout', '推导空间几何', '建立示意房间与走道的几何关系。')
  const plan = tool('Layout', '生成建筑平面', '返回模拟布局状态，供 Reviewer 复核。')
  thinking('正在推导平面几何')
  geometry(1800)
  plan(420)
  agent('Layout', 'done', '交接平面推导结果', 0.38)
  handoff('Layout', 'Reviewer', '移交平面推导结果')
  say('平面推导已转入审查，正在核对各功能分区面积和门诊交通流线。')
  const review = tool('Reviewer', '校核面积、交通流线与设计约束', '完成流程演示，待收到真实资料后逐项核验。')
  review(1750)
  agent('Reviewer', 'done', '提交审查意见', 0.29)
  handoff('Reviewer', 'Lead', '提交审查意见')
  say('**本轮模拟协作已完成。**\n\n- 需求分析梳理了门诊功能分区和房间面积。\n- 拓扑与平面环节整理了候诊、诊疗和公共交通空间的关系。\n- 审查环节演示了面积、流线与约束的核对过程。\n\n正式设计仍需确认场地条件、建设规模和适用规范。')
  agent('Lead', 'done', '汇总协作成果', 0.48)
  done()
  return steps
}
