import { appendMockAnswer } from './answers'
import type { DesignStudy } from './design-study'
import type { RunEvent, Turn } from '../features/chat/runEvents'
import type { ToolCall } from '../features/execution/tool-call'
import { toolVisual } from '../features/execution/tool-registry'
import type { ToolKey } from '../features/execution/tool-registry'
import type { CrewStatus } from '../features/crew/crew-shared'
import { decisionStudyRequests, decisionStudySummary, defaultDecisionSummary, defaultStudyDecisions } from './decision-study'
import type { DecisionRequest } from '../features/decision/decision-types'

const roles = {
  Lead: ['#3676cc', '协调设计委派与成果交接'],
  Analyst: ['#9259ca', '梳理门诊功能需求与面积'],
  Topology: ['#1689a2', '推导空间邻接关系与流线'],
  Layout: ['#be742f', '将空间关系转译为平面几何'],
  Reviewer: ['#32835c', '复核面积、流线及设计约束'],
}
type Role = keyof typeof roles
const invocationId = (role: Role) => `invoke-${role.toLowerCase()}-1`
export type MockStep = { delay: number; event: RunEvent | ((turn: Turn) => RunEvent) } |
  { waitForDecisions: string[] }

export function mockConversation(turnIndex: number, study?: DesignStudy, fullDecisionDemo = false): MockStep[] {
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
  const tool = (role: Role, key: ToolKey | 'check_entrance_notes', result: string, options: {
    error?: string; cancelled?: boolean; retryOf?: string; name?: string; findings?: ToolCall['findings']
  } = {}) => {
    const call: ToolCall = { id: `tool-${++serial}`, agentId: invocationId(role), key, name: options.name,
      status: 'running', retryOf: options.retryOf }
    push({ type: 'tool', tool: call })
    return { id: call.id, finish: (delay = 1250) => push({ type: 'tool', tool: { ...call,
      status: options.error ? 'failed' : options.cancelled ? 'cancelled' : 'done',
      result, findings: options.findings, error: options.error, source: `Mock · ${toolVisual(call).label}样例` } }, delay) }
  }
  const done = () => push({ type: 'status', status: 'done' }, 650)
  const ask = (request: DecisionRequest) => push({ type: 'decision-request', turnId: String(turnIndex), request }, 90)
  const waitFor = (requests: DecisionRequest[]) => {
    push({ type: 'status', status: 'waiting', label: '等待确认门诊设计条件' })
    steps.push({ waitForDecisions: requests.map(request => request.id) })
    push({ type: 'status', status: 'running' })
  }

  if (study) {
    say(study.intro)
    crew('正在协调门诊需求与资料研究')
    agent('Lead', 'active', '协调策划与拓扑验证', .12)
    agent('Analyst', 'active', '整理门诊知识和案例', .08)
    handoff('Lead', 'Analyst', '委派需求策划')
    const standards = tool('Analyst', 'retrieve_standards', '命中门诊部用房条文的演示记录。', {
      findings: study.sources.filter(source => source.kind === 'standard'),
    })
    const cases = tool('Analyst', 'recommend_cases', '返回四个公开案例的演示记录。', {
      findings: study.sources.filter(source => source.kind === 'case'),
    })
    thinking('正在核对本地规范和公开案例')
    standards.finish(1650)
    cases.finish(1050)
    if (fullDecisionDemo) {
      say('案例与规范的初步梳理已完成。有几项设计条件需要你确认，审查可以先核对案例中的公共流线。')
      agent('Topology', 'active', '整理用地边界与空间组织条件', .15)
      agent('Reviewer', 'active', '并行核对公共流线', .08)
      handoff('Lead', 'Reviewer', '委派公共流线复核')
      const review = tool('Reviewer', 'analyze_circulation', '演示复核候诊、取药与公共通道的交叉位置。')
      decisionStudyRequests.slice(0, -1).forEach(ask)
      review.finish(2450)
      ask(decisionStudyRequests[4])
      agent('Lead', 'waiting', '等待设计条件确认后汇总', .16)
      waitFor(decisionStudyRequests)
      agent('Lead', 'active', '汇总已确认的设计条件', .26)
      thinking('正在据已确认条件组织门诊空间')
      handoff('Analyst', 'Topology', '交接已确认的门诊需求')
      agent('Analyst', 'done', '交接确认后的功能及面积条件', .48)
      const topology = tool('Topology', 'design_topology', '依据确认的功能和用地条件，整理本轮概念组织及待复核关系。')
      topology.finish(1350)
      agent('Topology', 'done', '交接概念组织意见', .39)
      handoff('Topology', 'Reviewer', '移交概念组织意见供复核')
      const verify = tool('Reviewer', 'review_constraints', '已整理需在后续平面中实测的面积和流线条件。')
      verify.finish(950)
      agent('Reviewer', 'done', '提交复核范围与待核对条件', .31)
      agent('Lead', 'done', '汇总门诊组织与复核要点', .43)
      const replyId = 'decision-study'
      push({ type: 'answer-sources', replyId, sources: study.sources })
      steps.push({ delay: 280, event: turn => ({ type: 'answer-delta', replyId, delta: decisionStudySummary(turn) }) })
      push({ type: 'answer-suggestions', replyId, suggestions: study.suggestions.slice(1) })
      done()
      return steps
    }
    const decisions = defaultStudyDecisions(study.focus)
    const confirm = () => {
      decisions.forEach(ask)
      agent('Lead', 'waiting', '等待设计条件确认', .18)
      waitFor(decisions)
      agent('Lead', 'active', '衔接已确认的设计条件', .26)
    }
    if (study.focus === 'plan') {
      agent('Topology', 'active', '核对场地边界', .11)
      handoff('Lead', 'Topology', '委派场地边界核对')
      say('已完成初步需求分析，请确认门诊定位、优先功能和场地边界。')
      confirm()
    }
    say('已整理本地条文与公开案例。先按公共服务、诊疗、医技、药事和后勤分区配面积，再把空间需求编入任务书。')
    if (study.focus === 'brief') confirm()
    const area = tool('Analyst', 'calculate_area', study.areaSummary)
    const brief = tool('Analyst', 'draft_program', '形成五个分区的示例面积额度，列出拟配置空间和待确认条件。')
    thinking('正在核算分区面积与任务书')
    area.finish(1350)
    brief.finish(750)
    agent('Analyst', 'done', '提交任务书与面积表', .49)
    handoff('Analyst', 'Lead', '交接任务书和资料')
    say('面积表已形成。我会把主要功能区转换为代表性空间实例，再检查患者与后勤路径是否出现明显冲突。')
    crew('正在推敲空间关系与交通组织')
    agent('Topology', 'active', '构建空间实例与关系', .15)
    agent('Reviewer', 'active', '复核面积基线与范围', .08)
    handoff('Lead', 'Topology', '委派空间关系设计')
    handoff('Lead', 'Reviewer', '并行复核面积')
    const instances = tool('Topology', 'build_space_instances', `从任务书抽取 ${study.topology.nodes.length} 个代表性空间节点。`)
    const verifyArea = tool('Reviewer', 'verify_program_area', '五个分区净面积之和与示例总额一致。')
    thinking('正在构建空间实例')
    instances.finish(1350)
    verifyArea.finish(500)
    const graph = tool('Topology', 'design_topology', `整理 ${study.topology.edges.length} 条示例空间关系。`)
    const validate = tool('Topology', 'validate_topology', '演示图中的入口、候诊、诊疗及取药节点可以通过公共主廊关联。')
    graph.finish(1450)
    validate.finish(750)
    agent('Topology', 'done', '交接空间关系图', .42)
    handoff('Topology', 'Reviewer', '移交关系图供复核')
    say('已形成空间关系草图。接下来复核候诊与取药是否占用主通道，以及后勤路径需要在哪些位置保持分隔。')
    crew('正在复核示例成果')
    const check = tool('Reviewer', 'analyze_circulation', '标出主廊与取药队列的潜在冲突，复查后勤与公共候诊分隔。')
    thinking('正在复核空间关系与流线')
    check.finish(1350)
    if (study.focus === 'review') confirm()
    agent('Reviewer', 'done', '提交待核对项', .35)
    handoff('Reviewer', 'Lead', '汇总成果与待核对项')
    agent('Lead', 'done', '汇总演示结果', .46)
    say('以下是本轮模拟的设计分析、任务书与空间拓扑图。')
    const replyId = appendMockAnswer(push, study)
    steps.push({ delay: 120, event: turn => ({ type: 'answer-delta', replyId, delta: defaultDecisionSummary(turn, decisions) }) })
    done()
    return steps
  }

  if (turnIndex % 3 === 2) {
    say('我会核对本轮模拟任务使用的项目资料。')
    crew('正在核对项目资料')
    agent('Lead', 'active', '检查资料可用性', 0.08)
    const source = tool('Lead', 'read_source', '项目资料读取失败。', { error: '模拟资料不可用' })
    thinking('正在检查项目资料')
    push({ type: 'status', status: 'waiting', label: '模拟等待用户确认资料' }, 650)
    push({ type: 'status', status: 'running' }, 1600)
    thinking('正在重新检查项目资料')
    source.finish(1100)
    push({ type: 'status', status: 'failed', label: '模拟资料不可用，本轮已结束' }, 200)
    return steps
  }

  if (turnIndex % 3 === 1) {
    say('我会在本轮复核与当前条件相关的设计约束，并整理需要进一步确认的事项。')
    crew('正在复核设计约束')
    agent('Lead', 'active', '整理本轮核对范围', 0.09)
    agent('Reviewer', 'active', '核对流线与面积条件', 0.04)
    handoff('Lead', 'Reviewer', '委派专项复核')
    const check = tool('Reviewer', 'review_constraints', '已整理本轮待确认的设计条件。')
    thinking('正在核对设计条件')
    check.finish()
    say('我会补充核对出入口尺寸和主要交通流线。')
    const measure = tool('Reviewer', 'measure', '已读取侧栏演示场地的尺寸样例。')
    const route = tool('Reviewer', 'analyze_circulation', '已整理门诊入口、候诊和诊疗区的主要流线。')
    const notes = tool('Reviewer', 'check_entrance_notes', '已整理需进一步确认的出入口条件。', { name: '整理出入口说明' })
    measure.finish(1300)
    route.finish(350)
    notes.finish(350)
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
  const codes = tool('Analyst', 'retrieve_standards', '汇总门诊分区与交通组织的待核对项。')
  const cases = tool('Analyst', 'recommend_cases', '整理同类门诊项目的候诊与诊疗组织方式。')
  thinking('正在分析设计需求')
  codes.finish(1600)
  cases.finish(550)
  say('已梳理门诊功能配置。接下来会复核房间数量、面积及功能分区之间的关系。')
  const area = tool('Analyst', 'calculate_area', '完成房间面积汇总与分区核对。')
  const brief = tool('Analyst', 'validate_brief', '完成模拟功能清单与任务书字段校验。')
  area.finish(1700)
  brief.finish(350)
  agent('Analyst', 'done', '完成门诊需求策划', 0.52)
  handoff('Analyst', 'Lead', '提交需求分析')
  say('需求策划阶段结束。接下来会组织候诊、诊疗和公共交通空间之间的连接。')
  crew('正在组织空间拓扑设计')
  agent('Topology', 'active', '推导空间拓扑与流线', 0.16)
  handoff('Lead', 'Topology', '委派空间拓扑设计')
  const prior = tool('Topology', 'read_domain_graph', '读取候诊、诊疗与公共交通空间的关联样例。')
  const gcn = tool('Topology', 'predict_connectivity', '本次调用超时，等待模拟重试。', { error: '模拟推理服务超时' })
  thinking('正在组织空间关系')
  gcn.finish(1900)
  agent('Topology', 'paused', '等待推理重试', 0.22)
  push({ type: 'status', status: 'paused', label: '空间拓扑设计已暂停，等待模拟重试' })
  push({ type: 'status', status: 'running' }, 1900)
  agent('Topology', 'active', '重试候选关系推理', 0.24)
  prior.finish(850)
  say('空间关系推理的首次模拟调用超时，正在重试。推理结果将作为候选关系交由拓扑校验。')
  const retry = tool('Topology', 'predict_connectivity', '返回候选连通关系。', { retryOf: gcn.id })
  const topology = tool('Topology', 'validate_topology', '核对候诊、诊疗与公共交通的主要连接。')
  retry.finish()
  topology.finish(450)
  agent('Topology', 'done', '完成空间关系分析', 0.36)
  handoff('Topology', 'Lead', '提交空间关系分析')
  say('空间关系已整理。平面推导和前置约束复核将并行进行，布局完成后再检查交通流线。')
  crew('正在组织平面设计与审查')
  agent('Lead', 'active', '协调平面设计与审查', 0.40)
  agent('Layout', 'active', '推导建筑平面', 0.13)
  agent('Reviewer', 'active', '复核前置设计约束', 0.12)
  handoff('Lead', 'Layout', '委派平面设计')
  handoff('Lead', 'Reviewer', '委派前置约束复核')
  const geometry = tool('Layout', 'derive_geometry', '建立示意房间与走道的几何关系。')
  const plan = tool('Layout', 'generate_layout', '返回模拟布局状态，供 Reviewer 复核。')
  const constraints = tool('Reviewer', 'review_prerequisites', '已核对平面生成前的限制条件。')
  const extra = tool('Layout', 'check_site_constraints', '模拟任务缺少补充场地条件，已取消该项检查。', { cancelled: true })
  thinking('正在推导平面几何')
  constraints.finish(1600)
  extra.finish(450)
  geometry.finish(650)
  plan.finish(420)
  agent('Layout', 'done', '交接平面推导结果', 0.38)
  handoff('Layout', 'Reviewer', '移交平面推导结果')
  say('平面推导已转入审查，正在核对各功能分区面积和门诊交通流线。')
  const review = tool('Reviewer', 'review_layout', '完成流程演示，待收到真实资料后逐项核验。')
  review.finish(1750)
  agent('Reviewer', 'done', '提交审查意见', 0.29)
  handoff('Reviewer', 'Lead', '提交审查意见')
  say('**本轮模拟协作已完成。**\n\n- 需求分析梳理了门诊功能分区和房间面积。\n- 拓扑与平面环节整理了候诊、诊疗和公共交通空间的关系。\n- 审查环节演示了面积、流线与约束的核对过程。\n\n正式设计仍需确认场地条件、建设规模和适用规范。')
  agent('Lead', 'done', '汇总协作成果', 0.48)
  done()
  return steps
}
