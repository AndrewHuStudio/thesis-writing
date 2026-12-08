import type { ToolCall } from './tool-call'

export const executionIconPaths = {
  Network: 'M9 2h6v6H9zM2 16h6v6H2zM16 16h6v6h-6zM12 8v4m-7 4v-4h14v4',
  BookOpen: 'M12 6c-3-2.5-6-3-10-2v15c4-1 7-.5 10 2 3-2.5 6-3 10-2V4c-4-1-7-.5-10 2v15',
  Globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM2 12h20M12 2c5 5.5 5 14.5 0 20-5-5.5-5-14.5 0-20Z',
  Calculator: 'M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm2 5h8m-8 5h.01m4 0h.01m4 0h.01m-8 4h.01m4 0h.01m4 0h.01',
  FileText: 'M5 2h9l5 5v15H5zM14 2v5h5M8 12h8m-8 4h8',
  GitFork: 'M5 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm14 0a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm-7 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM5 9v1a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3V9m-7 4v3',
  Workflow: 'M3 3h7v7H3zM14 14h7v7h-7zM7 10v5a3 3 0 0 0 3 3h4',
  LayoutGrid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  Pentagon: 'm12 2 10 7.5-3.8 11.7H5.8L2 9.5Z',
  Ruler: 'm2 16 14-14 6 6L8 22zm4-4 2 2m1-5 3 3m1-7 2 2',
  Route: 'M5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm14-12a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM8 18h8a3 3 0 0 0 0-6H8a3 3 0 0 1 0-6h8',
  ShieldCheck: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Zm-3-10 2 2 4-4',
  Database: 'M20 6c0 2.2-3.6 4-8 4S4 8.2 4 6s3.6-4 8-4 8 1.8 8 4ZM4 6v12c0 2.2 3.6 4 8 4s8-1.8 8-4V6M4 12c0 2.2 3.6 4 8 4s8-1.8 8-4',
  RefreshCw: 'M20 8a8 8 0 0 0-13.7-1.7L3 10m0-6v6h6m-6 6a8 8 0 0 0 13.7 1.7L21 14m0 6v-6h-6',
  Box: 'm12 2 9 5v10l-9 5-9-5V7Zm0 20V12m9-5-9 5-9-5',
  Wrench: 'M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94z',
  ChevronDown: 'm6 9 6 6 6-6',
  Check: 'm5 12 4 4L19 6',
  AlertCircle: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 7v6m0 4h.01',
  Loader: 'M12 3a9 9 0 1 1-9 9',
  X: 'm6 6 12 12M18 6 6 18',
} as const

export type ExecutionIconName = keyof typeof executionIconPaths
type ToolVisual = { label: string; icon: ExecutionIconName; retrySubject?: string }

export const collaborationVisual = { label: '智能体协作', icon: 'Network' } as const

const tools = {
  retrieve_standards: { label: '检索医疗建筑规范', icon: 'BookOpen' },
  recommend_cases: { label: '搜索建筑案例', icon: 'Globe' },
  calculate_area: { label: '计算空间面积', icon: 'Calculator' },
  draft_program: { label: '编制设计任务书', icon: 'FileText' },
  validate_brief: { label: '校验设计任务书', icon: 'FileText' },
  predict_connectivity: { label: '调用 GCN 推理', icon: 'GitFork', retrySubject: 'GCN 推理' },
  build_space_instances: { label: '构建空间实例', icon: 'LayoutGrid' },
  verify_program_area: { label: '复核分区面积', icon: 'Calculator' },
  design_topology: { label: '设计空间拓扑', icon: 'Workflow' },
  validate_topology: { label: '校验空间拓扑关系', icon: 'Workflow' },
  generate_layout: { label: '生成建筑平面', icon: 'LayoutGrid' },
  analyze_site: { label: '分析场地边界', icon: 'Pentagon' },
  check_site_constraints: { label: '检查补充场地约束', icon: 'Pentagon' },
  measure: { label: '测量场地尺寸', icon: 'Ruler' },
  analyze_circulation: { label: '分析交通流线', icon: 'Route' },
  review_design: { label: '专业规范审查', icon: 'ShieldCheck' },
  review_constraints: { label: '复核设计约束', icon: 'ShieldCheck' },
  review_prerequisites: { label: '复核前置约束', icon: 'ShieldCheck' },
  review_layout: { label: '校核面积、交通流线与设计约束', icon: 'ShieldCheck' },
  read_source: { label: '读取项目资料', icon: 'FileText' },
  read_shared_state: { label: '读取共享状态', icon: 'Database' },
  read_domain_graph: { label: '读取领域先验图', icon: 'Database' },
  derive_geometry: { label: '推导空间几何', icon: 'Box' },
} as const satisfies Record<string, ToolVisual>

export type ToolKey = keyof typeof tools

export function toolVisual(call: Pick<ToolCall, 'key' | 'name' | 'retryOf'>): ToolVisual {
  const registered: ToolVisual | undefined = call.key && Object.hasOwn(tools, call.key) ? tools[call.key as ToolKey] : undefined
  const label = registered?.label ?? call.name?.trim() ?? ''
  if (call.retryOf) {
    const subject = registered?.retrySubject ?? label
    return { label: subject ? `重试 ${subject}` : '工具重试', icon: 'RefreshCw' }
  }
  return registered ?? { label: label || '工具调用', icon: 'Wrench' }
}

export const executionStatus = {
  running: { label: '执行中', icon: 'Loader' },
  done: { label: '已完成', icon: 'Check' },
  failed: { label: '失败', icon: 'AlertCircle' },
  cancelled: { label: '已取消', icon: 'X' },
} as const satisfies Record<ToolCall['status'], ToolVisual>
