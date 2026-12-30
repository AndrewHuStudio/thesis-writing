import type { Turn } from '../features/chat/runEvents'
import type { BatchReceipt, DecisionAnswer, DecisionBatch, DecisionEvent, DecisionRequest } from '../features/decision/decision-types'
import type { SiteBoundaries } from '../features/decision/site-boundaries'
import { designStudyBody } from './design-study'
import { siteBoundaryRequest } from './decisions'
import { outpatientGrossArea } from './outpatient-program.ts'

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
    question: '哪些功能需要优先配置？', allowCustom: true,
    options: [
      { id: 'sample', label: '检验与采样', description: '靠近公共候诊。', recommended: true },
      { id: 'pharmacy', label: '门诊药房', description: '临近回程路径。' },
      { id: 'treatment', label: '治疗与处置', description: '邻接诊室组团。' },
    ] },
  { id: 'circulation', taskId: 'organization', agentId: 'invoke-topology-1', kind: 'choice', allowCustom: false,
    question: '是否将后勤流线分设列为设计条件？',
    options: [
      { id: 'retain', label: '保留原设计条件' },
      { id: 'adopt', label: '采用后勤流线分设', description: '沿服务侧安排补给和污物外运，减少与患者主路径交叉。' },
    ] },
] satisfies DecisionRequest[]

const markdownText = (text: string) => text.replace(/[\\`*_{}\[\]()<>#+.!|~]/g, '\\$&').replace(/\r?\n/g, ' ')

function acceptedSummary(turn: Turn, id: string) {
  const receipt = turn.decisionBatch?.receipt
  return receipt?.status === 'accepted' ? receipt.results.find(result => result.decisionId === id)?.summary : undefined
}

const submittedAnswer = (turn: Turn, id: string) =>
  turn.decisionBatch?.submission?.answers.find(item => item.decisionId === id)?.answer

export function validateMockAnswer(request: DecisionRequest, answer: DecisionAnswer, site?: SiteBoundaries) {
  if (request.kind === 'input' && answer.kind === 'text') {
    const value = Number(answer.value)
    return value >= 1000 && value <= 10000 ? { summary: `${value.toLocaleString('zh-CN')} ㎡` }
      : { message: '请输入 1,000 至 10,000 ㎡ 之间的有效建筑面积（本场景范围）。' }
  }
  if (answer.kind === 'rhino-action') {
    if (answer.action === 'site-boundaries' && site?.redline.status === 'confirmed' && site.setback.status === 'confirmed') {
      const redline = site.redline.geometry.area.toLocaleString('zh-CN')
      const setback = site.setback.geometry.area.toLocaleString('zh-CN')
      return { summary: `已确认模拟场地 · 用地面积 ${redline} ㎡ · 可建面积 ${setback} ㎡` }
    }
    if ('label' in request && 'selection' in answer) return { summary: `已完成「${request.label}」（模拟）` }
    return { message: '请先完成红线和退线选择。' }
  }
  if (request.kind === 'choice' && answer.kind === 'choice') return {
    summary: request.options.find(option => option.id === answer.optionId)!.label,
  }
  if (answer.kind === 'text') return { summary: answer.value }
  if (request.kind === 'multi-select' && answer.kind === 'multi-select') {
    const labels = request.options.filter(option => answer.optionIds.includes(option.id)).map(option => option.label)
    if (answer.text) labels.push(answer.text)
    return { summary: labels.join('、') }
  }
  return { message: '答复与待决事项不匹配。' }
}

export function mockDecisionResponse(batch: DecisionBatch): { event: DecisionEvent; delay: number }[] {
  const { turnId, batchId, attemptId, answers } = batch.submission!
  const scope = { turnId, batchId }
  const reply = (receipt: BatchReceipt) => ({ event: { type: 'decision-batch-receipt' as const, ...scope, receipt }, delay: 520 })
  const results = []
  for (const { decisionId, answer } of answers) {
    const record = batch.records.get(decisionId)!
    const validation = validateMockAnswer(record.request, answer, record.site)
    if (validation.message) return [reply({ attemptId, status: 'rejected', message: validation.message, decisionId })]
    results.push({ decisionId, summary: validation.summary! })
  }
  return [
    reply({ attemptId, status: 'accepted', results }),
    { event: { type: 'decision-batch-resume', ...scope, attemptId }, delay: 850 },
  ]
}
export function decisionStudyReport(turn: Turn) {
  const summary = (id: string) => acceptedSummary(turn, id) ?? '待确认'
  const approval = submittedAnswer(turn, 'circulation')
  const organization = submittedAnswer(turn, 'organization')
  const layout = organization?.kind === 'choice' && organization.optionId === 'clusters'
    ? '把分诊和导引设在入口，候诊按诊区配置，采样、取药等共享节点由公共交通串联。'
    : organization?.kind === 'choice' && organization.optionId === 'spine'
      ? '由主要入口进入公共主廊，沿主廊布置候诊与诊疗组团，在回程侧核对取药与出口的衔接。'
      : '并列比较公共主廊式与分组候诊式，先核对候诊分布、取药回流及共享节点到达距离。'
  const organizationLabel = markdownText(summary('organization'))
  const area = submittedAnswer(turn, 'area')
  const grossArea = area?.kind === 'text' ? Number(area.value) : undefined
  const setback = turn.decisionBatch?.records.get('site-boundaries')?.site?.setback
  const exceedsFootprint = grossArea !== undefined && setback?.status === 'confirmed' && grossArea > setback.geometry.area
  const confirmation = `### 本轮人工确认

本轮确认的建筑面积为 **${summary('area')}**，优先配置 **${markdownText(summary('functions'))}**。${grossArea !== undefined && grossArea !== outpatientGrossArea
    ? `下文采用 ${outpatientGrossArea.toLocaleString('zh-CN')} m² 首层样本用于比较，房间配置尚需按本轮规模调整。`
    : '下文采用对应规模的首层样本。'}

**场地条件**　${summary('site-boundaries')}。${exceedsFootprint
    ? '建设规模超过当前模拟退线内的面积，单层方案需复核场地容量，并比较调整规模或采用多层的可行性。'
    : ''}

- **空间组织**　${organizationLabel}。${layout}
- **后勤流线**　${approval?.kind === 'choice' && approval.optionId === 'adopt'
    ? '按确认条件从服务侧组织独立后勤路径，下一轮检查补给和污物外运与公共主廊的交叉点。'
    : '维持原设计条件，将后勤与门诊公共流线的交叉纳入下一轮专项复核。'}
`
  return designStudyBody(confirmation)
}
