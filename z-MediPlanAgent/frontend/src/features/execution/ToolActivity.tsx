import { useState } from 'react'
import type { ReactNode } from 'react'
import { ExecutionDisclosure } from './ExecutionDisclosure'
import { ExecutionIcon } from './ExecutionIcon'
import { executionStatus, toolVisual } from './tool-registry'
import type { ToolCall } from './tool-call'

function ToolState({ state, showLabel = false }: { state: ToolCall['status']; showLabel?: boolean }) {
  const { icon, label } = executionStatus[state]
  return (
    <span className="chat-tool-state" data-state={state} title={label}
      role={showLabel ? undefined : 'img'} aria-label={showLabel ? undefined : label}>
      <ExecutionIcon name={icon} />
      {showLabel && label}
    </span>
  )
}

export function ToolReceipt({ call, agentName, retryName }: {
  call: ToolCall
  agentName: string
  retryName?: string
}) {
  const { icon, label } = toolVisual(call)
  return (
    <div className="chat-tool-receipt" data-call-id={call.id} data-state={call.status}>
      <ExecutionIcon name={icon} />
      <div className="execution-receipt-content">
        <div className="execution-receipt-heading">
          <strong>{agentName} · {label}</strong><ToolState state={call.status} showLabel />
        </div>
        {retryName && <p className="chat-tool-source">重试来源 · {retryName}</p>}
        {call.result && <p>{call.result}</p>}
        {call.source && <p className="chat-tool-source">证据来源 · {call.source}</p>}
        {call.error && <p className="chat-tool-error">错误 · {call.error}</p>}
      </div>
    </div>
  )
}

export function ToolActivity({ calls, renderReceipt }: { calls: ToolCall[]; renderReceipt: (id: string) => ReactNode }) {
  const [open, setOpen] = useState(false)
  const visuals = calls.map(toolVisual)
  const state = calls.some(call => call.status === 'running') ? 'running' :
    calls.some(call => call.status === 'failed') ? 'failed' :
    calls.some(call => call.status === 'cancelled') ? 'cancelled' : 'done'
  return (
    <ExecutionDisclosure kind="tool" icon={visuals[0].icon} label={visuals.map(tool => tool.label).join('、')}
      open={open} onToggle={setOpen} detail={<ToolState state={state} />}>
      <ul className="chat-tool-receipts">
        {calls.map(call => <li key={call.id}>{renderReceipt(call.id)}</li>)}
      </ul>
    </ExecutionDisclosure>
  )
}
