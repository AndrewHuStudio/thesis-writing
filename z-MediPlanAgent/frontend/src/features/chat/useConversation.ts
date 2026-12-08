import { useEffect, useRef, useState } from 'react'
import { mockConversation } from '../../mocks/conversation'
import { mockAnswer } from '../../mocks/answers'
import { designStudy } from '../../mocks/design-study'
import { applyEvent, createTurn } from './runEvents'
import type { Message, RunEvent, Turn } from './runEvents'

export function useConversation() {
  const [turns, setTurns] = useState<Turn[]>([])
  const timer = useRef<number | undefined>(undefined)
  const running = useRef<string | null>(null)
  const count = useRef(0)

  useEffect(() => () => {
    window.clearTimeout(timer.current)
    running.current = null
  }, [])

  function receive(id: string, event: RunEvent) {
    const now = Date.now()
    setTurns(current => current.map(turn => turn.id === id ? applyEvent(turn, event, now) : turn))
  }

  function send(message: Message) {
    if (running.current) return
    const index = count.current++
    const id = String(index)
    const study = designStudy(message)
    const steps = study ? mockConversation(index, study) : mockAnswer(message) ?? mockConversation(index)
    const turn = createTurn(id, message, Date.now())
    running.current = id
    setTurns(current => [...current, turn])

    function schedule(stepIndex: number) {
      const step = steps[stepIndex]
      if (!step) {
        running.current = null
        return
      }
      timer.current = window.setTimeout(() => {
        if (running.current !== id) return
        receive(id, step.event)
        schedule(stepIndex + 1)
      }, step.delay)
    }
    schedule(0)
  }

  function stop() {
    const id = running.current
    if (id === null) return
    window.clearTimeout(timer.current)
    running.current = null
    receive(id, { type: 'status', status: 'stopped', label: '已停止模拟执行' })
  }

  return { turns, send, stop }
}
