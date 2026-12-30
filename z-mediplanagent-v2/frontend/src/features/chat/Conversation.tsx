import { lazy, memo, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { AgentCrew } from '../crew/agent-crew-clean'
import { crewHandoffs, crewRoot } from '../crew/crew-view'
import { ExecutionDisclosure } from '../execution/ExecutionDisclosure'
import { ToolActivity, ToolReceipt } from '../execution/ToolActivity'
import { collaborationVisual, toolVisual } from '../execution/tool-registry'
import { isTerminal } from './runEvents'
import type { Turn } from './runEvents'
import { IntakeReceipt } from './IntakeReceipt'
import { Thinking } from './Thinking'
import { DecisionReceipt } from '../decision/DecisionReceipt'
import type { DecisionRequest } from '../decision/decision-types'
import './conversation.css'

const ReplyMarkdown = lazy(() => import('./ReplyMarkdown').then(module => ({ default: module.ReplyMarkdown })))
const Answer = lazy(() => import('../answer/Answer').then(module => ({ default: module.Answer })))
const CrewTree = memo(AgentCrew)

function CrewRow({ turn, waiting, renderReceipt, onDecision }: {
  turn: Turn
  waiting: ReadonlyMap<string, DecisionRequest>
  renderReceipt: (id: string) => ReactNode
  onDecision: (id: string) => void
}) {
  const terminal = isTerminal(turn.status)
  const running = turn.status === 'running'
  const [override, setOverride] = useState<{ terminal: boolean; open: boolean }>()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (terminal) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [terminal])
  const elapsed = Math.max(0, Math.floor(((turn.ended ?? now) - turn.started) / 1000))
  const label = turn.status === 'done' ? '已完成多智能体协作' :
    turn.status === 'failed' ? '多智能体协作失败' :
    turn.status === 'stopped' ? '多智能体协作已停止' :
    turn.status === 'paused' ? '多智能体协作已暂停' :
    turn.status === 'waiting' ? '等待用户输入' : turn.crewLabel
  const open = override?.terminal === terminal ? override.open : !terminal
  const root = useMemo(() => crewRoot(turn.nodes, turn.tools, waiting), [turn.nodes, turn.tools, waiting])
  const handoffs = useMemo(() => crewHandoffs(turn.handoffs), [turn.handoffs])

  return (
    <ExecutionDisclosure kind="crew" icon={collaborationVisual.icon} label={label} running={running}
      open={open} onToggle={open => setOverride({ terminal, open })}
      detail={<span className="chat-elapsed">· {elapsed} 秒</span>}>
      {root && <div className="chat-crew-tree">
        <CrewTree root={root} handoffs={handoffs} suspended={!running} renderToolReceipt={renderReceipt} onDecision={onDecision} />
      </div>}
    </ExecutionDisclosure>
  )
}

const TurnView = memo(function TurnView({ turn, onSuggestion, onDecision }: {
  turn: Turn
  onSuggestion: (prompt: string) => void
  onDecision: (id: string) => void
}) {
  const names = useMemo(() => new Map(turn.nodes.map(({ agent }) => [agent.id, agent.name])), [turn.nodes])
  const tools = turn.tools
  const running = turn.status === 'running'
  const waiting = useMemo(() => {
    const agents = new Map<string, DecisionRequest>()
    if (!isTerminal(turn.status) && turn.decisionBatch && !turn.decisionBatch.resumed) for (const { request } of turn.decisionBatch.records.values()) {
      if (!agents.has(request.agentId)) agents.set(request.agentId, request)
    }
    return agents
  }, [turn.status, turn.decisionBatch])
  const renderReceipt = useCallback((id: string) => {
    const call = tools.get(id)
    if (!call) return null
    const previous = call.retryOf ? tools.get(call.retryOf) : undefined
    const retryName = previous ? toolVisual(previous).label : undefined
    return <ToolReceipt call={call} agentName={names.get(call.agentId) ?? call.agentId} retryName={retryName}
      running={running && !waiting.has(call.agentId)} />
  }, [names, running, tools, waiting])

  return (
    <article className="chat-turn" aria-label={`第 ${Number(turn.id) + 1} 轮对话`}>
      <div className="chat-user">
        {turn.message.text && <p>{turn.message.text}</p>}
        {turn.message.attachments.length > 0 && <ul aria-label="消息附件">
          {turn.message.attachments.map((label, index) => <li key={index}>{label}</li>)}
        </ul>}
      </div>
      <div className="chat-events">
        {turn.blocks.map((block, index) => {
          if (block.kind === 'text') return (
            <Suspense key={block.id} fallback={<div className="reply-markdown">{block.text}</div>}>
              <ReplyMarkdown text={block.text} streaming={turn.streaming === block.id} />
            </Suspense>
          )
          if (block.kind === 'answer') return (
            <Suspense key={block.id}>
              <Answer reply={block} streaming={turn.streaming === block.id} complete={turn.status === 'done'} onSuggestion={onSuggestion} />
            </Suspense>
          )
          if (block.kind === 'decision') return <DecisionReceipt key={block.id} items={block.items}
            answerComplete={turn.status === 'done' && turn.blocks.slice(index + 1)
              .some(reply => (reply.kind === 'answer' || reply.kind === 'text') && Boolean(reply.text.trim()))} />
          if (block.kind === 'crew') return <CrewRow key={block.id} turn={turn} renderReceipt={renderReceipt}
            waiting={waiting} onDecision={onDecision} />
          return <ToolActivity key={block.id} calls={block.callIds.map(id => tools.get(id)!)} running={running} waiting={waiting} />
        })}
        {turn.receipt && <IntakeReceipt receipt={turn.receipt} hasNote={Boolean(turn.message.text)} />}
        {running && turn.thinking && <Thinking label={turn.thinking} />}
        {turn.statusLabel && <p className="chat-run-status" role="status">{turn.statusLabel}</p>}
      </div>
    </article>
  )
})

export function Conversation({ turns, onSuggestion, onDecision, demo = false }: {
  demo?: boolean
  turns: Turn[]
  onSuggestion: (prompt: string) => void
  onDecision: (id: string) => void
}) {
  const scroll = useRef<HTMLDivElement>(null)
  const transcript = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const [showJump, setShowJump] = useState(false)

  useLayoutEffect(() => {
    const viewport = scroll.current
    const content = transcript.current
    if (!viewport || !content) return
    const observer = new ResizeObserver(() => {
      if (stick.current) viewport.scrollTop = viewport.scrollHeight
    })
    observer.observe(viewport)
    observer.observe(content)
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    const viewport = scroll.current
    stick.current = true
    if (viewport) viewport.scrollTop = viewport.scrollHeight
    setShowJump(false)
  }, [turns.length])

  function handleScroll() {
    const viewport = scroll.current
    if (!viewport) return
    stick.current = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 48
    setShowJump(!stick.current)
  }

  function jump() {
    const viewport = scroll.current
    if (!viewport) return
    stick.current = true
    viewport.scrollTop = viewport.scrollHeight
    setShowJump(false)
  }

  return (
    <section className="chat" aria-label="MediPlan 对话">
      <header className="chat-header">
        <strong>MediPlan</strong>
        {demo ? <span>四角色模拟演示 · <a href="./">返回本机预检</a></span> :
          <span>V2 本机预检 · <a href="?demo=crew" target="_blank" rel="noopener">多智能体调度演示 ↗</a></span>}
      </header>
      <div ref={scroll} className="chat-scroll" onScroll={handleScroll} tabIndex={0} aria-label="对话记录">
        <div ref={transcript} className="chat-transcript">
          {turns.map(turn => <TurnView turn={turn} key={turn.id} onSuggestion={onSuggestion} onDecision={onDecision} />)}
        </div>
      </div>
      {showJump && <button className="chat-jump" type="button" onClick={jump} aria-label="跳到最新消息"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.25"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 3v10m-4-4 4 4 4-4" /></svg></button>}
    </section>
  )
}
