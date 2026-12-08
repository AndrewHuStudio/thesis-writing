import { createContext, useContext, useRef } from 'react'
import type { AnswerSource } from './answer-types'
import { sourceKinds } from './answer-types'

export const CitationContext = createContext<{
  sources: ReadonlyMap<string, AnswerSource>
  anchor?: HTMLButtonElement
  open: (ids: string[], anchor: HTMLButtonElement, pinned: boolean) => void
  leave: () => void
} | null>(null)

export function CitationChip({ ids }: { ids: string[] }) {
  const citation = useContext(CitationContext)
  const ref = useRef<HTMLButtonElement>(null)
  if (!citation) return null
  const sources = ids.flatMap(id => {
    const source = citation.sources.get(id)
    return source ? [source] : []
  })
  if (!sources.length) return <span className="answer-citation-unavailable">引用不可用</span>
  const [first] = sources
  const valid = sources.map(source => source.id)
  return (
    <button ref={ref} type="button" className="answer-citation" data-source-ids={valid.join(',')}
      aria-label={`查看引用：${sources.map(source => source.title).join('、')}`}
      aria-haspopup="dialog" aria-expanded={Boolean(ref.current && citation.anchor === ref.current)}
      onPointerEnter={event => {
        if (event.pointerType === 'mouse') citation.open(valid, event.currentTarget, false)
      }}
      onPointerLeave={citation.leave}
      onClick={event => citation.open(valid, event.currentTarget, true)}>
      {sourceKinds[first.kind].label}{sources.length > 1 ? ` +${sources.length - 1}` : ''}
    </button>
  )
}
