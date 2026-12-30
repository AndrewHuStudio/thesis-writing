import type { DecisionAnswer, DecisionRequest } from '../features/decision/decision-types'
import type { SiteBoundaries } from '../features/decision/site-boundaries'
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
