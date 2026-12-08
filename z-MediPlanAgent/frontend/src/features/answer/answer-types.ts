export type AnswerSource = {
  id: string
  kind: 'case' | 'standard' | 'paper' | 'upload'
  title: string
  location?: string
  summary?: string
  url?: string
}

export type AnswerSuggestion = { id: string; label: string; prompt: string }

export type AnswerEvent =
  | { type: 'answer-delta'; replyId: string; delta: string }
  | { type: 'answer-sources'; replyId: string; sources: AnswerSource[] }
  | { type: 'answer-suggestions'; replyId: string; suggestions: AnswerSuggestion[] }

export type AnswerBlock = {
  kind: 'answer'
  id: string
  text: string
  sources: AnswerSource[]
  suggestions: AnswerSuggestion[]
}

export const sourceKinds = {
  case: { label: '建筑案例', icon: 'Globe' },
  standard: { label: '医疗建筑规范', icon: 'BookOpen' },
  paper: { label: '专业文献', icon: 'FileText' },
  upload: { label: '用户上传', icon: 'FileText' },
} as const

export function sourceWebUrl(value?: string) {
  if (!value || !/^https?:\/\//i.test(value)) return
  try {
    return new URL(value).href
  } catch {
    return undefined
  }
}
