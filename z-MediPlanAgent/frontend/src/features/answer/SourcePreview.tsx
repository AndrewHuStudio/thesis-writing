import { useCallback, useEffect, useLayoutEffect, useRef } from 'react'
import { ExecutionIcon } from '../execution/ExecutionIcon'
import type { AnswerSource } from './answer-types'
import { sourceKinds, sourceWebUrl } from './answer-types'

export type PreviewSelection = { ids: string[]; anchor: HTMLButtonElement; pinned: boolean }

export function SourcePreview({ selection, sources, onClose, onEnter, onLeave }: {
  selection: PreviewSelection
  sources: AnswerSource[]
  onClose: () => void
  onEnter: () => void
  onLeave: () => void
}) {
  const panel = useRef<HTMLDivElement>(null)
  const { anchor, pinned } = selection
  const close = useCallback((restoreFocus = false) => {
    onClose()
    if (restoreFocus && anchor.isConnected) anchor.focus({ preventScroll: true })
  }, [anchor, onClose])

  const place = useCallback(() => {
    const element = panel.current
    if (!element) return
    if (!anchor.isConnected) { close(); return }
    if (!element.matches(':popover-open')) element.showPopover()
    const trigger = anchor.getBoundingClientRect()
    const margin = 10
    const gap = 6
    const width = element.offsetWidth
    const height = element.offsetHeight
    const below = trigger.bottom + gap
    const above = trigger.top - height - gap
    const y = below + height <= window.innerHeight - margin || above < margin ? below : above
    element.style.left = `${Math.round(Math.max(margin, Math.min(trigger.left, window.innerWidth - width - margin)))}px`
    element.style.top = `${Math.round(Math.max(margin, Math.min(y, window.innerHeight - height - margin)))}px`
  }, [anchor, close])

  useLayoutEffect(() => place())
  useLayoutEffect(() => {
    if (pinned) panel.current?.querySelector('button')?.focus({ preventScroll: true })
  }, [anchor, pinned])

  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (event.target instanceof Node && !anchor.contains(event.target) && !panel.current?.contains(event.target)) close()
    }
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close(pinned)
    }
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    document.addEventListener('pointerdown', dismiss)
    document.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
      document.removeEventListener('pointerdown', dismiss)
      document.removeEventListener('keydown', key)
    }
  }, [anchor, close, pinned, place])

  return (
    <div ref={panel} popover="manual" role="dialog" aria-label="来源预览" className="answer-source-preview"
      onPointerEnter={onEnter} onPointerLeave={onLeave}>
      <header><strong>来源预览</strong><button type="button" onClick={() => close(pinned)} aria-label="关闭来源预览">
        <ExecutionIcon name="X" />
      </button></header>
      <ul>
        {sources.map(source => {
          const url = sourceWebUrl(source.url)
          return (
            <li key={source.id}>
              <span className="answer-source-type"><ExecutionIcon name={sourceKinds[source.kind].icon} />{sourceKinds[source.kind].label}</span>
              <strong>{source.title}</strong>
              {source.location && <p className="answer-source-location">{source.location}</p>}
              {source.summary && <p>{source.summary}</p>}
              {url && <a href={url} target="_blank" rel="noopener noreferrer">打开原网页</a>}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
