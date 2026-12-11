import { useCallback, useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import { useReducedMotion } from 'motion/react'
import { createGraphLayout } from './graph-layout'
import type { GraphNode } from './graph-layout'
import { TopologyScene } from './TopologyScene'
import { zoneGroups, zoneVisual } from './topology-taxonomy.ts'
import type { FunctionalZone } from './topology-taxonomy.ts'
import type { TopologyView } from './topology-types.ts'
import { useGraphScale } from './use-graph-scale'

type Point = { x: number; y: number }
type Camera = Point & { zoom: number }
type Gesture = { pointerId: number; start: Point; origin: Point; node?: GraphNode; moved: boolean }

const fitted: Camera = { x: 0, y: 0, zoom: 1 }
const minZoom = .75
const maxZoom = 4

export function TopologyGraph({ view }: { view: TopologyView }) {
  const reduceMotion = useReducedMotion()
  const [layout, setLayout] = useState(() => createGraphLayout(view, { animateOpening: !reduceMotion }))
  const base = layout.bounds
  const [camera, setCamera] = useState(fitted)
  const [selected, setSelected] = useState<string>()
  const [focused, setFocused] = useState<string>()
  const [zones, setZones] = useState<ReadonlySet<FunctionalZone>>(new Set())
  const present = new Set(view.nodes.map(node => node.semantics.functional_zone))
  const [dragging, setDragging] = useState(false)
  const [, setFrame] = useState(0)
  const gesture = useRef<Gesture | null>(null)
  const width = base.width / camera.zoom, height = base.height / camera.zoom
  const viewBox = [base.x + (base.width - width) / 2 + camera.x, base.y + (base.height - height) / 2 + camera.y, width, height]

  const { ref, scale } = useGraphScale(width, height)

  const zoom = useCallback((factor: number, anchor?: Point) => {
    setCamera(current => {
      const next = Math.min(maxZoom, Math.max(minZoom, current.zoom * factor))
      if (next === current.zoom) return current
      const shift = 1 / current.zoom - 1 / next
      return {
        x: current.x + (anchor?.x ?? 0) * base.width * shift,
        y: current.y + (anchor?.y ?? 0) * base.height * shift,
        zoom: next,
      }
    })
  }, [base.width, base.height])

  useEffect(() => {
    const svg = ref.current
    if (!svg) return

    const wheel = (event: WheelEvent) => {
      const mode = event.deltaMode
      if (!event.deltaY) return
      const matrix = svg.getScreenCTM()
      if (!matrix?.a || !matrix.d) return
      event.preventDefault()

      // Normalize against the rendered viewBox so consecutive wheel events can share a pending camera update.
      const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse())
      const box = svg.viewBox.baseVal
      const anchor = { x: (point.x - box.x) / box.width - .5, y: (point.y - box.y) / box.height - .5 }
      const unit = mode === WheelEvent.DOM_DELTA_LINE ? 16 :
        mode === WheelEvent.DOM_DELTA_PAGE ? svg.clientHeight : 1
      zoom(Math.exp(-event.deltaY * unit * .0018), anchor)
    }

    svg.addEventListener('wheel', wheel, { passive: false })
    return () => svg.removeEventListener('wheel', wheel)
  }, [ref, zoom])

  useEffect(() => {
    const { simulation } = layout
    simulation.on('tick', () => setFrame(frame => frame + 1))
    if (simulation.alpha() > simulation.alphaMin()) simulation.restart()
    return () => { simulation.stop().on('tick', null) }
  }, [layout])

  function select(id?: string) {
    setSelected(current => current === id ? undefined : id)
  }

  function toggleZone(zone: FunctionalZone) {
    setSelected(undefined)
    setZones(current => {
      const next = new Set(current)
      if (next.has(zone)) next.delete(zone)
      else next.add(zone)
      return next
    })
  }

  function reset() {
    setLayout(createGraphLayout(view))
    setCamera(fitted)
    setSelected(undefined)
    setFocused(undefined)
    setZones(new Set())
  }

  function start(event: PointerEvent<SVGSVGElement>) {
    if (!event.isPrimary || event.button !== 0) return
    const id = (event.target as Element).closest<SVGGElement>('[data-node]')?.dataset.node
    const node = id ? layout.nodes.get(id) : undefined
    gesture.current = {
      pointerId: event.pointerId, node, start: { x: event.clientX, y: event.clientY },
      origin: node ? { x: node.x, y: node.y } : camera, moved: false,
    }
    if (node) (event.target as Element).closest<SVGGElement>('[data-node]')?.focus({ preventScroll: true })
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function move(event: PointerEvent<SVGSVGElement>) {
    const active = gesture.current
    if (active?.pointerId !== event.pointerId) return
    const x = event.clientX - active.start.x, y = event.clientY - active.start.y
    const scale = event.currentTarget.getScreenCTM()?.a ?? 1
    if (!scale || (!active.moved && Math.hypot(x, y) < 5)) return
    if (!active.moved) {
      active.moved = true
      setDragging(true)
      if (active.node) layout.simulation.alpha(.24).alphaTarget(.13).restart()
    }
    if (active.node) {
      active.node.fx = active.origin.x + x / scale
      active.node.fy = active.origin.y + y / scale
    } else {
      setCamera(current => ({ ...current, x: active.origin.x - x / scale, y: active.origin.y - y / scale }))
    }
  }

  function end(event: PointerEvent<SVGSVGElement>) {
    const active = gesture.current
    if (active?.pointerId !== event.pointerId) return
    gesture.current = null
    setDragging(false)
    if (active.moved) layout.simulation.alphaTarget(0)
    else if (event.type === 'pointerup') select(active.node?.id)
  }

  return <>
    <div className="topology-controls" role="group" aria-label="图谱缩放">
      <button type="button" aria-label="放大图谱" disabled={camera.zoom >= maxZoom} onClick={() => zoom(1.25)}>+</button>
      <button type="button" aria-label="缩小图谱" disabled={camera.zoom <= minZoom} onClick={() => zoom(1 / 1.25)}>−</button>
      <output aria-label="图谱缩放比例">{Math.round(camera.zoom * 100)}%</output>
    </div>
    <div className="topology-filters" role="group" aria-label="功能分区">
      {zoneGroups.map(group => {
        const visible = group.zones.filter(zone => present.has(zone))
        if (!visible.length) return null
        return <ul key={group.label} aria-label={group.label}>
          {visible.map(zone => {
            const visual = zoneVisual(zone)
            return <li key={zone}>
              <button type="button" aria-pressed={zones.has(zone)} onClick={() => toggleZone(zone)}>
                <span style={{ backgroundColor: visual.color }} aria-hidden="true" />{visual.label}
              </button>
            </li>
          })}
        </ul>
      })}
    </div>
    <div className="topology-viewport">
      <svg ref={ref} className="topology-interactive" viewBox={viewBox.join(' ')} data-dragging={dragging || undefined}
        role="group" aria-label="空间关系图" aria-keyshortcuts="Home" tabIndex={0}
        onPointerDown={start} onPointerMove={move} onPointerUp={end}
        onPointerCancel={end} onLostPointerCapture={end} onDoubleClick={reset}
        onKeyDown={event => {
          if (event.key !== 'Home') return
          event.preventDefault()
          reset()
        }}>
        <TopologyScene layout={layout} scale={scale} selected={selected} focused={focused} zones={zones} onSelect={select} onFocus={setFocused} />
      </svg>
    </div>
  </>
}
