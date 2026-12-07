import { useState } from 'react'
import { TextShimmer } from '../../components/TextShimmer'
import { ExecutionDisclosure } from './ExecutionDisclosure'
import { ExecutionIcon } from './ExecutionIcon'
import { executionStatus, toolVisual } from './tool-registry'
import type { ToolCall } from './tool-call'

function ToolState({ state, running, showLabel = false }: {
  state: ToolCall['status']
  running: boolean
  showLabel?: boolean
}) {
  const { icon, label } = executionStatus[state]
  return (
    <span className="chat-tool-state" data-state={state} data-animated={(running && state === 'running') || undefined} title={label}
      role={showLabel ? undefined : 'img'} aria-label={showLabel ? undefined : label}>
      <ExecutionIcon name={icon} />
      {showLabel && label}
    </span>
  )
}

export function ToolReceipt({ call, agentName, retryName, running }: {
  call: ToolCall
  agentName: string
  retryName?: string
  running: boolean
}) {
  const { icon, label } = toolVisual(call)
  return (
    <div className="chat-tool-receipt" data-call-id={call.id} data-state={call.status}>
      <ExecutionIcon name={icon} />
      <div className="execution-receipt-content">
        <div className="execution-receipt-heading">
          <strong>{agentName} · {label}</strong><ToolState state={call.status} running={running} showLabel />
        </div>
        {retryName && <p className="chat-tool-source">重试来源 · {retryName}</p>}
        {call.result && <p>{call.result}</p>}
        {call.source && <p className="chat-tool-source">证据来源 · {call.source}</p>}
        {call.error && <p className="chat-tool-error">错误 · {call.error}</p>}
      </div>
    </div>
  )
}

function ToolStep({ call, running }: { call: ToolCall; running: boolean }) {
  const { icon, label } = toolVisual(call)
  const line = (
    <>
      <ExecutionIcon name={icon} />
      <TextShimmer active={running && call.status === 'running'} className="execution-label">{label}</TextShimmer>
      {call.status !== 'done' && <ToolState state={call.status} running={running} />}
    </>
  )

  return (
    <li className="chat-tool-step" data-call-id={call.id} data-state={call.status}>
      {call.status === 'failed' ? (
        <details className="chat-tool-failure">
          <summary className="chat-tool-line" title={`${label} · 查看错误详情`}>
            {line}
            <span className="chat-chevron"><ExecutionIcon name="ChevronDown" /></span>
          </summary>
          <p className="chat-tool-error">{call.error || '本次调用未返回具体错误信息。'}</p>
        </details>
      ) : <div className="chat-tool-line" title={label}>{line}</div>}
    </li>
  )
}

export function ToolActivity({ calls, running }: { calls: ToolCall[]; running: boolean }) {
  const [open, setOpen] = useState(false)
  const visuals = calls.map(toolVisual)
  const state = calls.some(call => call.status === 'running') ? 'running' :
    calls.some(call => call.status === 'failed') ? 'failed' :
    calls.some(call => call.status === 'cancelled') ? 'cancelled' : 'done'
  return (
    <ExecutionDisclosure kind="tool" icon={visuals[0].icon} label={visuals.map(tool => tool.label).join('、')}
      running={running && state === 'running'} open={open} onToggle={setOpen}
      detail={<ToolState state={state} running={running} />}>
      <ul className="chat-tool-steps">
        {calls.map(call => <ToolStep key={call.id} call={call} running={running} />)}
      </ul>
    </ExecutionDisclosure>
  )
}
