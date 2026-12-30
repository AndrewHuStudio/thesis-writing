import { useState } from 'react'
import type { DecisionBlock } from '../chat/runEvents'
import { ExecutionDisclosure } from '../execution/ExecutionDisclosure'

export function DecisionReceipt({ items, answerComplete }: { items: DecisionBlock['items']; answerComplete: boolean }) {
  const [override, setOverride] = useState<{ answerComplete: boolean; open: boolean }>()
  const open = override?.answerComplete === answerComplete ? override.open : !answerComplete
  return (
    <ExecutionDisclosure kind="decision" icon="Check" label="已确认的决策"
      detail={<span className="chat-elapsed">· {items.length} 项</span>} running={false}
      open={open} onToggle={open => setOverride({ answerComplete, open })}>
      <div className="chat-decision-items">
        {items.map(({ id, question, summary }) => (
          <div className="chat-decision-receipt" key={id}><div><strong>{question}</strong><p>{summary}</p></div></div>
        ))}
      </div>
    </ExecutionDisclosure>
  )
}
