import { useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import { createGraphLayout, graphBounds } from './graph-layout'
import type { GraphEdge, GraphNode } from './graph-layout'
import { topologyZones } from './topology-types'
import type { TopologyArtifact, TopologyNode } from './topology-types'

type Layout = ReturnType<typeof createGraphLayout>
type Point = { x: number; y: number }
type Camera = Point & { zoom: number }
type Gesture = { pointerId: number; start: Point; origin: Point; node?: GraphNode; moved: boolean }
type Selection = { node: string } | { zone: TopologyNode['zone'] }

const fitted: Camera = { x: 0, y: 0, zoom: 1 }

function edgePath(edge: GraphEdge) {
  const a = edge.source, b = edge.target
  const dx = b.x - a.x, dy = b.y - a.y
  const bend = Math.min(20, Math.hypot(dx, dy) * .085) * (edge.kind === 'access' ? 1 : -1)
  const distance = Math.hypot(dx, dy) || 1
  const nx = -dy / distance * bend, ny = dx / distance * bend
  return `M ${a.x} ${a.y} C ${a.x + dx * .32 + nx} ${a.y + dy * .32 + ny}, ${b.x - dx * .32 + nx} ${b.y - dy * .32 + ny}, ${b.x} ${b.y}`
}

// Shared SVG scene based on legacy GraphScene's zone colors, curved edges and focus behavior.
export function TopologyScene({ layout, compact = false, selection, onSelect }: {
  layout: Layout
  compact?: boolean
  selection?: Selection
  onSelect?: (id: string) => void
}) {
  const selected = selection && 'node' in selection ? selection.node : undefined
  const zone = selection && 'zone' in selection ? selection.zone : undefined
  const isLinked = (edge: GraphEdge) => selected
    ? edge.from === selected || edge.to === selected
    : Boolean(zone && edge.source.zone === zone && edge.target.zone === zone)
  const neighbors = new Set(selected ? [selected] : [])
  if (selected) for (const edge of layout.edges) {
    if (!isLinked(edge)) continue
    neighbors.add(edge.from)
    neighbors.add(edge.to)
  }
  return <>
    <g aria-hidden="true">
      {layout.edges.map(edge => {
        const linked = isLinked(edge)
        return <path key={`${edge.from}/${edge.to}/${edge.kind}`} d={edgePath(edge)}
          className="topology-edge" data-kind={edge.kind} data-linked={linked || undefined}
          data-muted={Boolean(selection && !linked) || undefined} />
      })}
    </g>
    {[...layout.nodes.values()].map(node => (
      <g key={node.id} className="topology-node" data-node={node.id} data-zone={node.zone}
        data-muted={(zone ? node.zone !== zone : Boolean(selected && !neighbors.has(node.id))) || undefined}
        data-highlighted={Boolean(zone && node.zone === zone) || undefined}
        data-related={Boolean(selected && neighbors.has(node.id)) || undefined} data-level={node.level}
        transform={`translate(${node.x} ${node.y})`} role={compact ? undefined : 'button'}
        tabIndex={compact ? undefined : 0} aria-label={compact ? undefined : node.label}
        aria-pressed={compact ? undefined : selected === node.id} onKeyDown={compact ? undefined : event => {
          if (event.key !== 'Enter' && event.key !== ' ') return
          event.preventDefault()
          onSelect?.(node.id)
        }}>
        <circle r={node.radius + (compact && node.level === 'room' ? 0 : 7)} className="topology-node-hit" />
        <circle r={node.radius} fill={topologyZones[node.zone].color} className="topology-node-dot" />
        {(!compact || node.level !== 'room') && <text textAnchor="middle" y={node.radius + 16}>{node.label}</text>}
      </g>
    ))}
  </>
}

export function TopologyGraph({ artifact }: { artifact: TopologyArtifact }) {
  const [layout, setLayout] = useState(() => createGraphLayout(artifact))
  const [base, setBase] = useState(() => graphBounds(layout.nodes))
  const [camera, setCamera] = useState(fitted)
  const [selection, setSelection] = useState<Selection>()
  const [dragging, setDragging] = useState(false)
  const [, setFrame] = useState(0)
  const gesture = useRef<Gesture | null>(null)
  const width = base.width / camera.zoom, height = base.height / camera.zoom
  const viewBox = [base.x + (base.width - width) / 2 + camera.x, base.y + (base.height - height) / 2 + camera.y, width, height]

  useEffect(() => {
    layout.simulation.on('tick', () => setFrame(frame => frame + 1))
    return () => { layout.simulation.stop().on('tick', null) }
  }, [layout])

  function select(id?: string) {
    setSelection(current => !id || (current && 'node' in current && current.node === id) ? undefined : { node: id })
  }

  function zoom(factor: number) {
    setCamera(current => ({ ...current, zoom: Math.min(3, Math.max(.75, current.zoom * factor)) }))
  }

  function reset() {
    const next = createGraphLayout(artifact)
    setLayout(next)
    setBase(graphBounds(next.nodes))
    setCamera(fitted)
    setSelection(undefined)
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
      <button type="button" aria-label="放大图谱" disabled={camera.zoom >= 3} onClick={() => zoom(1.25)}>+</button>
      <button type="button" aria-label="缩小图谱" disabled={camera.zoom <= .75} onClick={() => zoom(1 / 1.25)}>−</button>
      <output aria-label="图谱缩放比例">{Math.round(camera.zoom * 100)}%</output>
    </div>
    <div className="topology-viewport">
      <svg className="topology-interactive" viewBox={viewBox.join(' ')} data-dragging={dragging || undefined}
        data-overview={camera.zoom <= 1.25 || undefined}
        role="group" aria-label="空间关系图" aria-keyshortcuts="Home" tabIndex={0}
        onPointerDown={start} onPointerMove={move} onPointerUp={end}
        onPointerCancel={end} onLostPointerCapture={end} onDoubleClick={reset}
        onKeyDown={event => {
          if (event.key !== 'Home') return
          event.preventDefault()
          reset()
        }}>
        <TopologyScene layout={layout} selection={selection} onSelect={select} />
      </svg>
    </div>
    <ul className="topology-legend" aria-label="功能分区">
      {Object.entries(topologyZones).map(([key, zone]) => {
        const id = key as TopologyNode['zone']
        const active = Boolean(selection && 'zone' in selection && selection.zone === id)
        return <li key={id}>
          <button type="button" aria-pressed={active} onClick={() => setSelection(active ? undefined : { zone: id })}>
            <span style={{ backgroundColor: zone.color }} aria-hidden="true" />{zone.label}
          </button>
        </li>
      })}
    </ul>
  </>
}
