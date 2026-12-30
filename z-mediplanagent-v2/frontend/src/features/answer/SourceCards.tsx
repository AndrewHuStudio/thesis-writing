import { useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import { ExecutionIcon } from '../execution/ExecutionIcon'
import type { AnswerSource } from './answer-types'
import { sourceKinds } from './answer-types'

export function SourceCards({ sources, highlighted, onOpen }: {
  sources: AnswerSource[]
  highlighted: string[]
  onOpen: (id: string, anchor: HTMLButtonElement) => void
}) {
  const strip = useRef<HTMLDivElement>(null)
  const [overflowing, setOverflowing] = useState(false)
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ id: number; x: number; left: number; moved: boolean } | null>(null)

  useEffect(() => {
    const list = strip.current
    if (!list) return
    const measure = () => setOverflowing(list.scrollWidth > list.clientWidth + 1)
    const shiftWheel = (event: WheelEvent) => {
      if (!event.shiftKey || event.ctrlKey || !event.cancelable) return
      const { deltaMode, deltaX, deltaY } = event
      if (deltaX || !deltaY || list.scrollWidth <= list.clientWidth + 1) return
      const unit = deltaMode === WheelEvent.DOM_DELTA_PAGE ? list.clientWidth :
        deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1
      event.preventDefault()
      list.scrollLeft += deltaY * unit
    }
    const resize = new ResizeObserver(measure)
    resize.observe(list)
    measure()
    list.addEventListener('wheel', shiftWheel, { passive: false })
    return () => {
      resize.disconnect()
      list.removeEventListener('wheel', shiftWheel)
    }
  }, [sources.length])

  const primary = highlighted[0]
  useEffect(() => {
    const list = strip.current
    if (!list || !primary) return
    const card = Array.from(list.children).find(child => child instanceof HTMLElement && child.dataset.sourceId === primary)
    if (!card) return
    const viewport = list.getBoundingClientRect()
    const bounds = card.getBoundingClientRect()
    if (bounds.left < viewport.left) list.scrollLeft += bounds.left - viewport.left
    else if (bounds.right > viewport.right) list.scrollLeft += bounds.right - viewport.right
  }, [primary])

  function startDrag(event: PointerEvent<HTMLDivElement>) {
    drag.current = null
    if (event.pointerType !== 'mouse' || event.button !== 0 || !overflowing) return
    drag.current = { id: event.pointerId, x: event.clientX, left: event.currentTarget.scrollLeft, moved: false }
  }

  function moveDrag(event: PointerEvent<HTMLDivElement>) {
    const active = drag.current
    if (active?.id !== event.pointerId || (event.buttons & 1) === 0) return
    const distance = event.clientX - active.x
    if (!active.moved && Math.abs(distance) < 6) return
    if (!active.moved) {
      active.moved = true
      event.currentTarget.setPointerCapture(active.id)
      setDragging(true)
    }
    event.currentTarget.scrollLeft = active.left - distance
  }

  function finishDrag() {
    setDragging(false)
  }

  return (
    <section className="answer-sources" aria-label="参考资料">
      <header><h3>参考资料</h3><span>{sources.length} 项来源</span></header>
      <div ref={strip} className="answer-source-strip" role="group" aria-label="来源卡片" tabIndex={overflowing ? 0 : undefined}
        data-overflow={overflowing || undefined} data-dragging={dragging || undefined}
        onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={finishDrag}
        onPointerCancel={finishDrag} onLostPointerCapture={finishDrag}
        onClickCapture={event => {
          if (!event.detail || !drag.current?.moved) return
          drag.current = null
          event.stopPropagation()
        }}>
        {sources.map(source => (
          <button type="button" key={source.id} className="answer-source-card" data-source-id={source.id}
            data-current={highlighted.includes(source.id) || undefined} aria-haspopup="dialog"
            onClick={event => onOpen(source.id, event.currentTarget)}>
            <span className="answer-source-type"><ExecutionIcon name={sourceKinds[source.kind].icon} />{sourceKinds[source.kind].label}</span>
            <strong>{source.title}</strong>
            {source.location && <span className="answer-source-location" title={source.location}>{source.location}</span>}
          </button>
        ))}
      </div>
    </section>
  )
}
