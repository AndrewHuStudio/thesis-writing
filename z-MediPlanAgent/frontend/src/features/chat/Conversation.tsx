import { lazy, memo, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { AgentCrew } from '../crew/agent-crew-clean'
import { crewRoot, isTerminal } from './runEvents'
import type { ToolCall, Turn } from './runEvents'
import { Thinking } from './Thinking'
import './conversation.css'

const ReplyMarkdown = lazy(() => import('./ReplyMarkdown').then(module => ({ default: module.ReplyMarkdown })))
const CrewTree = memo(AgentCrew)

const icons = {
  crew: 'M2 2h5v5H2zM9 9h5v5H9zM4.5 7v4.5H9',
  tool: 'M4 2.5h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1Zm2 4 1.5 1.5L6 9.5M9 9.5h2',
  chevron: 'm5.5 6 2.5 3 2.5-3',
  down: 'M8 3v10m-4-4 4 4 4-4',
  done: 'm4 8 2.5 2.5L12 5',
  warning: 'M8 2 1.5 13h13L8 2Zm0 4v3m0 2h.01',
}

function Glyph({ name }: { name: keyof typeof icons }) {
  return <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.25"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={icons[name]} /></svg>
}

function Disclosure({ kind, label, detail, open, onToggle, children }: {
  kind: 'crew' | 'tool'
  label: string
  detail?: ReactNode
  open: boolean
  onToggle: (open: boolean) => void
  children: ReactNode
}) {
  return (
    <details className={`chat-disclosure chat-${kind}`} open={open}>
      <summary onClick={event => { event.preventDefault(); onToggle(!open) }}>
        <Glyph name={kind} />
        <span>{label}</span>
        {detail}
        <span className="chat-chevron"><Glyph name="chevron" /></span>
      </summary>
      {open && children}
    </details>
  )
}

const toolStatus = { running: '执行中', done: '已完成', failed: '失败', stopped: '已停止' }

function ToolRow({ calls }: { calls: ToolCall[] }) {
  const [open, setOpen] = useState(false)
  const state = calls.some(call => call.status === 'running') ? 'running' :
    calls.some(call => call.status === 'failed') ? 'failed' :
    calls.some(call => call.status === 'stopped') ? 'stopped' : 'done'
  return (
    <Disclosure kind="tool" label={calls.map(call => call.name).join('、')} open={open} onToggle={setOpen}
      detail={<span className="chat-tool-state" data-state={state} aria-label={toolStatus[state]}>
        {state === 'running' ? <span className="chat-activity-dot" /> : state === 'done' ? <Glyph name="done" /> :
          state === 'failed' ? <Glyph name="warning" /> : '已停止'}
      </span>}>
      <ul className="chat-tool-receipts">
        {calls.map(call => (
          <li key={call.id}>
            <div><strong>{call.agent} · {call.name}</strong><span>{toolStatus[call.status]}</span></div>
            {call.result && <p>{call.result}</p>}
            {call.source && <p className="chat-tool-source">证据来源 · {call.source}</p>}
            {call.error && <p className="chat-tool-error">错误 · {call.error}</p>}
          </li>
        ))}
      </ul>
    </Disclosure>
  )
}

function CrewRow({ turn }: { turn: Turn }) {
  const terminal = isTerminal(turn.status)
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
    turn.status === 'paused' ? '多智能体协作已暂停' : turn.crewLabel
  const open = override?.terminal === terminal ? override.open : !terminal
  const root = useMemo(() => crewRoot(turn.nodes), [turn.nodes])

  return (
    <Disclosure kind="crew" label={label} open={open} onToggle={open => setOverride({ terminal, open })}
      detail={<span className="chat-elapsed">· {elapsed} 秒</span>}>
      {root && <div className="chat-crew-tree">
        <CrewTree root={root} handoffs={turn.handoffs} suspended={terminal || turn.status === 'paused'} />
      </div>}
    </Disclosure>
  )
}

const TurnView = memo(function TurnView({ turn }: { turn: Turn }) {
  return (
    <article className="chat-turn" aria-label={`第 ${Number(turn.id) + 1} 轮对话`}>
      <div className="chat-user">
        {turn.message.text && <p>{turn.message.text}</p>}
        {turn.message.attachments.length > 0 && <ul aria-label="随消息发送的资料">
          {turn.message.attachments.map((label, index) => <li key={index}>{label}</li>)}
        </ul>}
      </div>
      <div className="chat-events">
        {turn.blocks.map(block => {
          if (block.kind === 'text') return (
            <Suspense key={block.id} fallback={<div className="reply-markdown">{block.text}</div>}>
              <ReplyMarkdown text={block.text} streaming={turn.streaming === block.id} />
            </Suspense>
          )
          if (block.kind === 'crew') return <CrewRow key={block.id} turn={turn} />
          return <ToolRow key={block.id} calls={block.calls} />
        })}
        {turn.status === 'running' && turn.thinking && <Thinking label={turn.thinking} />}
        {turn.statusLabel && <p className="chat-run-status" role="status">{turn.statusLabel}</p>}
      </div>
    </article>
  )
})

export function Conversation({ turns }: { turns: Turn[] }) {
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
      <header className="chat-header"><strong>MediPlan</strong><span>模拟运行</span></header>
      <div ref={scroll} className="chat-scroll" onScroll={handleScroll} tabIndex={0} aria-label="对话记录">
        <div ref={transcript} className="chat-transcript">
          {turns.map(turn => <TurnView turn={turn} key={turn.id} />)}
        </div>
      </div>
      {showJump && <button className="chat-jump" type="button" onClick={jump} aria-label="跳到最新消息"><Glyph name="down" /></button>}
    </section>
  )
}
