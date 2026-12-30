import { zoneVisual } from './topology-taxonomy.ts'
import type { FunctionalZone } from './topology-taxonomy.ts'
import type { createGraphLayout, GraphEdge, GraphNode } from './graph-layout'

function edgePath(edge: GraphEdge) {
  const a = edge.source, b = edge.target
  const dx = b.x - a.x, dy = b.y - a.y
  const distance = Math.hypot(dx, dy) || 1
  const bend = Math.min(16, distance * .13) * (edge.kind === 'access' ? .4 : -1)
  return `M ${a.x} ${a.y} Q ${(a.x + b.x) / 2 - dy / distance * bend} ${(a.y + b.y) / 2 + dx / distance * bend} ${b.x} ${b.y}`
}

function placeLabels(nodes: GraphNode[], fontSize: number, rank: (node: GraphNode) => number) {
  const occupied: { x: number; y: number; right: number; bottom: number }[] = []
  const labels = new Set<string>()
  const candidates = nodes.map(node => ({ node, priority: rank(node) })).filter(row => row.priority > 0)
  candidates.sort((a, b) => b.priority - a.priority)
  for (const { node } of candidates) {
    const width = Array.from(node.label).reduce((sum, char) => sum + (char.charCodeAt(0) > 127 ? 1 : .62), .35) * fontSize
    const box = { x: node.x - width / 2, right: node.x + width / 2,
      y: node.y + node.radius + 3, bottom: node.y + node.radius + 5 + fontSize }
    if (occupied.some(other => box.x < other.right && box.right > other.x && box.y < other.bottom && box.bottom > other.y)) continue
    occupied.push(box)
    labels.add(node.id)
  }
  return labels
}

export function TopologyScene({ layout, scale, compact = false, selected, focused, zones, onSelect, onFocus }: {
  layout: ReturnType<typeof createGraphLayout>
  scale: number
  compact?: boolean
  selected?: string
  focused?: string
  zones?: ReadonlySet<FunctionalZone>
  onSelect?: (id: string) => void
  onFocus?: (id: string | undefined) => void
}) {
  const filtered = Boolean(zones?.size)
  const highlighted = (node: GraphNode) => Boolean(zones?.has(node.semantics.functional_zone))
  const linked = (edge: GraphEdge) => selected ? edge.route.includes(selected) :
    filtered && edge.route.every(id => highlighted(layout.nodes.get(id)!))
  const neighbors = new Set(selected ? [selected] : [])
  if (selected) for (const edge of layout.edges) {
    if (edge.route.includes(selected)) for (const id of edge.route) neighbors.add(id)
  }
  const muted = (node: GraphNode) => selected ? !neighbors.has(node.id) : filtered && !highlighted(node)
  const nodes = [...layout.nodes.values()]
  const fontSize = 11 / Math.max(.15, scale)
  const labels = placeLabels(nodes, fontSize, node => {
    if (node.id === focused) return 5
    if (node.id === selected) return 4
    if (neighbors.has(node.id)) return 3
    if (muted(node)) return 0
    if (node.semantics.type === 'entrance') return 2.5
    if (node.landmark) return 2
    return !compact && scale >= (filtered ? .63 : 1.05) ? 1 : 0
  })
  return <>
    <g aria-hidden="true">
      {layout.edges.map(edge => <path key={`${edge.id}/${edge.source.id}`} d={edgePath(edge)}
        className="topology-edge" data-kind={edge.kind} data-linked={linked(edge) || undefined}
        data-muted={((selected || filtered) && !linked(edge)) || undefined} />)}
    </g>
    {nodes.map(node => {
      const zone = node.semantics.functional_zone
      return <g key={node.id} className="topology-node" data-node={node.id} data-zone={zone}
        data-muted={muted(node) || undefined} data-highlighted={highlighted(node) || undefined}
        data-related={neighbors.has(node.id) || undefined}
        transform={`translate(${node.x} ${node.y})`} role={compact ? undefined : 'button'}
        tabIndex={compact ? undefined : 0} aria-label={compact ? undefined : node.label}
        aria-pressed={compact ? undefined : node.id === selected}
        onFocus={compact ? undefined : () => onFocus?.(node.id)} onBlur={compact ? undefined : () => onFocus?.(undefined)}
        onKeyDown={compact ? undefined : event => {
          if (event.key !== 'Enter' && event.key !== ' ') return
          event.preventDefault()
          onSelect?.(node.id)
        }}>
        {!compact && <title>{node.label} · {zoneVisual(zone).label}</title>}
        <circle r={node.radius + 5} className="topology-node-hit" />
        <circle r={node.radius} fill={zoneVisual(zone).color} className="topology-node-dot" />
      </g>
    })}
    <g className="topology-labels" fontSize={fontSize} aria-hidden="true">
      {nodes.filter(node => labels.has(node.id)).map(node => <text key={node.id} textAnchor="middle"
        x={node.x} y={node.y + node.radius + 3 + fontSize * .8}>{node.label}</text>)}
    </g>
  </>
}
