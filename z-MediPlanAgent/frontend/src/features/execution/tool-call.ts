export type ToolCall = {
  id: string
  agentId: string
  key?: string
  name?: string
  status: 'running' | 'done' | 'failed' | 'cancelled'
  retryOf?: string
  result?: string
  source?: string
  error?: string
}
