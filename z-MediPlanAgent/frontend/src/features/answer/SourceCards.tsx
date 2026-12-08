import { useState } from 'react'
import { ExecutionIcon } from '../execution/ExecutionIcon'
import type { AnswerSource } from './answer-types'
import { sourceKinds } from './answer-types'

const shownByDefault = 3

export function SourceCards({ sources, highlighted, onOpen }: {
  sources: AnswerSource[]
  highlighted: string[]
  onOpen: (id: string, anchor: HTMLButtonElement) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const extra = sources.length - shownByDefault
  const visible = expanded ? sources : sources.slice(0, shownByDefault)
  const hiddenHighlight = !expanded && sources.slice(shownByDefault).some(source => highlighted.includes(source.id))

  return (
    <section className="answer-sources" aria-label="参考资料">
      <header><h3>参考资料</h3><span>{sources.length} 项来源</span></header>
      <div className="answer-source-grid" data-expanded={expanded || undefined}>
        {visible.map(source => (
          <button type="button" key={source.id} className="answer-source-card" data-source-id={source.id}
            data-current={highlighted.includes(source.id) || undefined} aria-haspopup="dialog"
            onClick={event => onOpen(source.id, event.currentTarget)}>
            <span className="answer-source-type"><ExecutionIcon name={sourceKinds[source.kind].icon} />{sourceKinds[source.kind].label}</span>
            <strong>{source.title}</strong>
            {source.location && <span className="answer-source-location" title={source.location}>{source.location}</span>}
          </button>
        ))}
        {extra > 0 && (
          <button type="button" className="answer-source-more" aria-expanded={expanded}
            data-current={hiddenHighlight || undefined} aria-label={expanded ? '收起其他来源' : `查看其他 ${extra} 项来源`}
            onClick={() => setExpanded(value => !value)}>
            {expanded ? '收起' : <><strong>+{extra}</strong><span>更多</span></>}
          </button>
        )}
      </div>
    </section>
  )
}
