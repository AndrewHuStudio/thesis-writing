import type { Turn } from '../features/chat/runEvents'
import type { DecisionRequest, Receipt, Submission } from '../features/decision/decision-types'
import type { SiteBoundaries } from '../features/decision/site-boundaries'
import type { DesignStudy } from './design-study'
import { siteBoundaryRequest } from './decisions'

export const decisionStudyRequests = [
  { id: 'organization', taskId: 'planning', agentId: 'invoke-analyst-1', kind: 'choice',
    question: '门诊优先采用哪种空间组织？',
    options: [
      { id: 'spine', label: '公共主廊式', description: '诊区沿主廊展开，便于患者辨认方向。', recommended: true },
      { id: 'clusters', label: '分组候诊式', description: '按诊区分散候诊，减少集中等待。' },
      { id: 'delegate', label: '由智能体提出建议', description: '结合案例比较两种布局。' },
    ] },
  { id: 'area', taskId: 'planning', agentId: 'invoke-analyst-1', kind: 'input',
    question: '本轮按多少建筑面积推敲？', label: '总建筑面积', unit: '㎡', inputMode: 'decimal',
    description: '请输入本次设计范围内的总建筑面积。' },
  siteBoundaryRequest,
  { id: 'functions', taskId: 'planning', agentId: 'invoke-analyst-1', kind: 'multi-select',
    question: '哪些功能需要优先配置？',
    options: [
      { id: 'sample', label: '检验与采样', description: '靠近公共候诊。', recommended: true },
      { id: 'pharmacy', label: '门诊药房', description: '临近回程路径。' },
      { id: 'treatment', label: '治疗与处置', description: '邻接诊室组团。' },
    ] },
  { id: 'circulation', taskId: 'review', agentId: 'invoke-reviewer-1', kind: 'approval',
    question: '是否将后勤流线分设列为设计条件？',
    change: '沿服务侧安排补给和污物外运，减少与患者主路径交叉。' },
] satisfies DecisionRequest[]

const positioningRequest = {
  id: 'positioning', taskId: 'planning', agentId: 'invoke-analyst-1', kind: 'choice', confirmSelection: true,
  question: '你希望采用哪种门诊建设定位？',
  options: [
    { id: 'general', label: '综合门诊', description: '配置常规诊疗与共享辅助空间。' },
    { id: 'specialty', label: '专科门诊', description: '围绕特定专科开展功能策划。' },
    { id: 'delegate', label: '由智能体提出建议', description: '结合项目资料确定定位。', recommended: true },
  ],
} satisfies DecisionRequest

export function defaultStudyDecisions(focus: DesignStudy['focus']): DecisionRequest[] {
  const functions = decisionStudyRequests.find(request => request.id === 'functions')!
  if (focus === 'plan') return [positioningRequest, functions, siteBoundaryRequest]
  return [focus === 'brief' ? functions : decisionStudyRequests.find(request => request.id === 'circulation')!]
}

const markdownText = (text: string) => text.replace(/[\\`*_{}\[\]()<>#+.!|~]/g, '\\$&').replace(/\r?\n/g, ' ')

function decisionSummaryLine(turn: Turn, request: DecisionRequest) {
  const record = turn.decisions.get(request.id)
  const receipt = record?.receipt
  if (receipt?.status !== 'accepted') return ''
  const answer = record?.submission?.answer
  if (request.kind === 'choice') {
    const next = answer?.kind === 'choice' && answer.optionId === 'general'
      ? '以共享候诊、医技与药事空间为基础，组织综合诊疗组团。'
      : answer?.kind === 'choice' && answer.optionId === 'specialty'
        ? '下一步先核对专科服务流程和设备条件，再细化诊疗组团。'
        : '把定位偏好与案例对照，在下一轮细化科室、配套与服务范围。'
    return `**门诊定位：${markdownText(receipt.summary)}**。${next}`
  }
  const implications = request.kind === 'rhino-action'
    ? '后续平面推敲沿用该模拟可建范围。当前拓扑表达空间关系，实际边界与出入口仍待测绘核对。'
    : request.kind === 'multi-select'
      ? '下一步先细化所选功能的房间数量、设备条件和邻接要求，面积表保留其余分区的策划额度。'
      : answer?.kind === 'approval' && answer.approved
        ? '后续图纸把后勤分设作为已确认的设计条件，并逐处标注补给、污物外运和患者路径的交叉点。'
        : '保留示例方案的原有设计条件，将后勤与患者路径的交叉列为下一轮复核项。'
  return `**${receipt.summary}**。${implications}`
}

export function defaultDecisionSummary(turn: Turn, requests: DecisionRequest[]) {
  const summaries = requests.map(request => decisionSummaryLine(turn, request)).filter(Boolean)
  return summaries.length ? `\n\n### 本轮人工确认\n\n${summaries.join('\n\n')}` : ''
}

export function mockDecisionReceipt(request: DecisionRequest, submission: Submission, site?: SiteBoundaries): Receipt {
  const { answer, attemptId } = submission
  const accept = (summary: string): Receipt => ({ attemptId, status: 'accepted', summary })
  if (request.kind === 'input' && answer.kind === 'text') {
    const value = Number(answer.value.trim())
    if (Number.isFinite(value) && value >= 1000 && value <= 10000) return accept(`${value.toLocaleString('zh-CN')} ㎡`)
    return { attemptId, status: 'rejected', message: '请输入 1,000 至 10,000 ㎡ 之间的有效建筑面积（本场景范围）。' }
  }
  if (request.kind === 'rhino-action' && answer.kind === 'rhino-action') {
    if (request.action === 'site-boundaries' && answer.action === 'site-boundaries' &&
      site?.redline.status === 'confirmed' && site.setback.status === 'confirmed') {
      const redline = site.redline.geometry.area.toLocaleString('zh-CN')
      const setback = site.setback.geometry.area.toLocaleString('zh-CN')
      return accept(`已确认模拟场地 · 用地面积 ${redline} ㎡ · 可建面积 ${setback} ㎡`)
    }
    if (!('selection' in answer) || !('label' in request))
      return { attemptId, status: 'rejected', message: '请先完成红线和退线选择。' }
    if (!answer.selection) return { attemptId, status: 'cancelled', message: '已取消模拟选择，可以重新操作。' }
    if (answer.selection === 'open') return { attemptId, status: 'failed',
      message: request.action === 'entrance' ? '所选位置无效，请重新选择。' : '所选边界未闭合，请重新选择。' }
    if (answer.selection === 'stale') return { attemptId, status: 'expired', message: '该模拟选择已过期，请重新选择。' }
    if (answer.selection !== 'closed') return { attemptId, status: 'rejected', message: '未收到有效的模拟选择。' }
    return accept(`已完成「${request.label}」（模拟）`)
  }
  if (request.kind === 'choice' && answer.kind === 'choice')
    return accept(request.options.find(option => option.id === answer.optionId)!.label)
  if (answer.kind === 'text') return accept(answer.value)
  if (request.kind === 'multi-select' && answer.kind === 'multi-select')
    return accept(request.options.filter(option => answer.optionIds.includes(option.id)).map(option => option.label).join('、'))
  if (answer.kind === 'approval') return accept(answer.approved ? '同意分设后勤流线' : '保留原设计条件')
  return { attemptId, status: 'rejected', message: '答复与待决事项不匹配。' }
}

export function decisionStudySummary(turn: Turn) {
  const summary = (id: string) => {
    const receipt = turn.decisions.get(id)?.receipt
    return receipt?.status === 'accepted' ? receipt.summary : '待确认'
  }
  const approval = turn.decisions.get('circulation')?.submission?.answer
  const organization = turn.decisions.get('organization')?.submission?.answer
  const layout = organization?.kind === 'choice' && organization.optionId === 'clusters'
    ? '把分诊和导引设在入口，候诊按诊区配置，采样、取药等共享节点由公共交通串联。'
    : organization?.kind === 'choice' && organization.optionId === 'spine'
      ? '由主要入口进入公共主廊，沿主廊布置候诊与诊疗组团，在回程侧核对取药与出口的衔接。'
      : '并列比较公共主廊式与分组候诊式，先核对候诊分布、取药回流及共享节点到达距离。'
  const organizationLabel = summary('organization').replace(/[\\`*_{}\[\]()<>#+.!|~]/g, '\\$&').replace(/\r?\n/g, ' ')
  return `## 门诊空间组织与复核要点

本轮按 **${summary('area')}** 的建筑面积和用户确认的模拟可建范围开展概念推敲，优先配置 **${summary('functions')}**。

**场地条件**　${summary('site-boundaries')}。

- **空间组织**　${organizationLabel}。${layout}
- **后勤流线**　${approval?.kind === 'approval' && approval.approved
    ? '按确认条件从服务侧组织独立后勤路径，下一轮检查补给和污物外运与公共主廊的交叉点。'
    : '维持原设计条件，将后勤与门诊公共流线的交叉纳入下一轮专项复核。'}
- **复核范围**　公开案例 {{cite:strada,parkland,va-kernersville}} 用于比较候诊与诊疗组织，规范资料 {{cite:gb51039-outpatient}} 用于定位待核对条文。边界和案例检索均为模拟，方案仍需以实测场地和适用条文复核。
`
}
