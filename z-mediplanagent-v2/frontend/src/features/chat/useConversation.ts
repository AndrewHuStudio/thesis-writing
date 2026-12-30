import { useEffect, useRef, useState } from 'react'
import { inspectLocal } from '../../bridge/local'
import type { Inspect, Receipt, Submission } from '../../contracts/intake'
import { applyEvent, createTurn } from './runEvents'
import type { Turn } from './runEvents'

export function useConversation(inspect: Inspect = inspectLocal) {
  const [turns, setTurns] = useState<Turn[]>([])
  const pending = useRef<AbortController | null>(null)
  const sequence = useRef(0)
  useEffect(() => () => pending.current?.abort(), [])

  async function send(input: Submission) {
    if (pending.current) return false
    const controller = new AbortController()
    pending.current = controller
    const message = { text: input.text, attachments: input.sources.map(s => s.file.name) }
    const turn = createTurn(String(sequence.current++), message, Date.now())
    setTurns(prev => [...prev, { ...turn, thinking: '正在本机读取资料并核对 V2 输入…' }])

    function finish(status: 'done' | 'failed' | 'stopped', label: string, receipt?: Receipt) {
      const finished = applyEvent({ ...turn, receipt }, { type: 'status', status, label }, Date.now())
      setTurns(prev => prev.map(item => item.id === turn.id ? finished : item))
    }

    try {
      const receipt = await inspect(input, controller.signal)
      controller.signal.throwIfAborted()
      const checked = receipt.check.state === 'checked'
      const label = checked ? '本机预检结束，未启动智能体。' : '草稿与附件已保留，未启动智能体。'
      finish(receipt.check.state === 'blocked' ? 'failed' : 'done', label, receipt)
      return checked
    } catch (error) {
      if (controller.signal.aborted) {
        finish('stopped', '已取消本机预检，草稿与附件已保留。')
      } else {
        const reason = error instanceof Error && !(error instanceof TypeError) ?
          error.message : '无法连接本机预检服务，请检查调试入口。'
        finish('failed', reason + ' 草稿与附件已保留。')
      }
      return false
    } finally {
      pending.current = null
    }
  }

  function stop() { pending.current?.abort() }
  // A preflight cannot accept design decisions or pick Rhino objects.
  const unavailable = () => false
  return { turns, send, stop, saveDecisionDraft: unavailable,
    submitDecisionBatch: unavailable, selectSite: unavailable }
}
