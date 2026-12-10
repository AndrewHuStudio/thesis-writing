import type { ReactNode } from 'react'
import { TextShimmer } from '../../components/TextShimmer'
import { ExecutionIcon } from './ExecutionIcon'
import type { ExecutionIconName } from './tool-registry'
import './execution.css'

export function ExecutionDisclosure({ kind, icon, label, detail, running, open, onToggle, children }: {
  kind: 'crew' | 'tool' | 'decision'
  icon: ExecutionIconName
  label: string
  detail: ReactNode
  running: boolean
  open: boolean
  onToggle: (open: boolean) => void
  children: ReactNode
}) {
  return (
    <details className={`chat-disclosure chat-${kind}`} open={open}>
      <summary title={label} onClick={event => { event.preventDefault(); onToggle(!open) }}>
        <ExecutionIcon name={icon} />
        <TextShimmer active={running} className="execution-label">{label}</TextShimmer>
        {detail}
        <span className="chat-chevron"><ExecutionIcon name="ChevronDown" /></span>
      </summary>
      {open && children}
    </details>
  )
}
