import type { ReactNode } from 'react'
import { ExecutionIcon } from './ExecutionIcon'
import type { ExecutionIconName } from './tool-registry'
import './execution.css'

export function ExecutionDisclosure({ kind, icon, label, detail, open, onToggle, children }: {
  kind: 'crew' | 'tool'
  icon: ExecutionIconName
  label: string
  detail: ReactNode
  open: boolean
  onToggle: (open: boolean) => void
  children: ReactNode
}) {
  return (
    <details className={`chat-disclosure chat-${kind}`} open={open}>
      <summary title={label} onClick={event => { event.preventDefault(); onToggle(!open) }}>
        <ExecutionIcon name={icon} />
        <span className="execution-label">{label}</span>
        {detail}
        <span className="chat-chevron"><ExecutionIcon name="ChevronDown" /></span>
      </summary>
      {open && children}
    </details>
  )
}
