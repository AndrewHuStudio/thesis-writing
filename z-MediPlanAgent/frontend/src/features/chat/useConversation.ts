import { useState } from 'react'
import { applyEvent, createTurn } from './runEvents'
import type { Message, Turn } from './runEvents'

export function useConversation() {
  const [turns, setTurns] = useState<Turn[]>([])

  function send(message: Message) {
    const now = Date.now()
    const turn = createTurn('0', message, now)
    setTurns([applyEvent(turn, {
      type: 'status', status: 'failed', label: '智能体服务未连接。消息未发送，草稿已保留。',
    }, now)])
    return false
  }

  // The host bridge is not connected. No pending run or decision can be acknowledged.
  const unavailable = () => false
  return { turns, send, stop: unavailable, saveDecisionDraft: unavailable,
    submitDecisionBatch: unavailable, selectSite: unavailable }
}
