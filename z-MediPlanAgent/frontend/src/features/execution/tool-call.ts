import type { AnswerSource } from '../answer/answer-types'

export type ToolCall = {
  id: string
  agentId: string
  key?: string
  name?: string
  status: 'running' | 'done' | 'failed' | 'cancelled'
  retryOf?: string
  result?: string
  findings?: AnswerSource[]
  source?: string
  error?: string
}
