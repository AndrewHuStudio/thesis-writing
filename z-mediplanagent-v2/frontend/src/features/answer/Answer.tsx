import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ReplyMarkdown } from '../chat/ReplyMarkdown'
import { ExecutionIcon } from '../execution/ExecutionIcon'
import { CitationChip, CitationContext } from './CitationChip'
import { SourceCards } from './SourceCards'
import { SourcePreview } from './SourcePreview'
import type { PreviewSelection } from './SourcePreview'
import type { AnswerBlock } from './answer-types'
import { sourceKinds, sourceWebUrl } from './answer-types'
import './answer.css'

const TopologyCard = lazy(() => import('../artifacts/topology/TopologyCard').then(module => ({ default: module.TopologyCard })))

const renderCitation = (ids: string[]) => <CitationChip ids={ids} />

export function Answer({ reply, streaming, complete, onSuggestion }: {
  reply: AnswerBlock
  streaming: boolean
  complete: boolean
  onSuggestion: (prompt: string) => void
}) {
  const [preview, setPreview] = useState<PreviewSelection | null>(null)
  const [copyStatus, setCopyStatus] = useState('')
  const body = useRef<HTMLDivElement>(null)
  const timer = useRef<number | undefined>(undefined)
  const sources = useMemo(() => new Map(reply.sources.map(source => [source.id, source])), [reply.sources])
  const hold = useCallback(() => window.clearTimeout(timer.current), [])

  useEffect(() => hold, [hold])

  const open = useCallback((ids: string[], anchor: HTMLButtonElement, pinned: boolean) => {
    hold()
    setPreview(current => {
      if (!pinned && current?.pinned) return current
      if (pinned && current?.pinned && current.anchor === anchor) return null
      return { ids, anchor, pinned }
    })
  }, [hold])

  const close = useCallback(() => {
    hold()
    setPreview(null)
  }, [hold])

  const leave = useCallback(() => {
    hold()
    timer.current = window.setTimeout(() => setPreview(current => current?.pinned ? current : null), 180)
  }, [hold])

  const citation = useMemo(() => ({ sources, anchor: preview?.anchor, open, leave }), [sources, preview?.anchor, open, leave])
  const previewSources = preview?.ids.flatMap(id => {
    const source = sources.get(id)
    return source ? [source] : []
  }) ?? []

  async function copyReply() {
    const text = body.current?.innerText.trim()
    if (!text) return
    const references = reply.sources.map(source => [
      `- ${source.title}（${sourceKinds[source.kind].label}）`,
      source.location,
      sourceWebUrl(source.url),
    ].filter(Boolean).join(' · '))
    const clipboardText = references.length ? `${text}\n\n参考资料\n${references.join('\n')}` : text
    try {
      await navigator.clipboard.writeText(clipboardText)
      setCopyStatus('已复制回复')
    } catch {
      setCopyStatus('复制失败，请手动选择正文。')
    }
  }

  return (
    <article className="answer" data-answer-id={reply.id} aria-busy={streaming}>
      {reply.sources.length > 0 && <SourceCards sources={reply.sources} highlighted={preview?.ids ?? []}
        onOpen={(id, anchor) => open([id], anchor, true)} />}
      {reply.text && (
        <div ref={body} className="answer-body">
          <CitationContext.Provider value={citation}>
            <ReplyMarkdown text={reply.text} streaming={streaming} renderCitation={renderCitation} />
          </CitationContext.Provider>
        </div>
      )}
      {reply.topology && <Suspense><TopologyCard key={reply.topology.id} artifact={reply.topology} /></Suspense>}
      {complete && reply.text && <>
        <div className="answer-actions">
          <button type="button" onClick={copyReply} aria-label="复制回复" title="复制回复">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M8 8h12v12H8zM16 8V4H4v12h4" />
            </svg>
          </button>
          <span role="status">{copyStatus}</span>
        </div>
        {reply.suggestions.length > 0 && (
          <section className="answer-suggestions" aria-label="推荐下一步">
            <h3>推荐下一步</h3>
            <ul>{reply.suggestions.map(suggestion => (
              <li key={suggestion.id}><button type="button" onClick={() => onSuggestion(suggestion.prompt)}>
                <span>{suggestion.label}</span><ExecutionIcon name="ChevronDown" />
              </button></li>
            ))}</ul>
          </section>
        )}
      </>}
      {preview && previewSources.length > 0 &&
        <SourcePreview selection={preview} sources={previewSources} onClose={close} onEnter={hold} onLeave={leave} />}
    </article>
  )
}
