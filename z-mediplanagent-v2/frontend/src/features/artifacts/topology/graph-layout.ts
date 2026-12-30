import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import { zoneGroups } from './topology-taxonomy.ts'
import type { FunctionalZone } from './topology-taxonomy.ts'
import type { TopologyEdge, TopologyNode, TopologyView } from './topology-types.ts'

export type GraphNode = TopologyNode & Required<Pick<SimulationNodeDatum, 'x' | 'y'>> & SimulationNodeDatum & {
  anchorX: number
  anchorY: number
  radius: number
  landmark: boolean
}
export type GraphEdge = TopologyEdge & SimulationLinkDatum<GraphNode> & { source: GraphNode; target: GraphNode }
const goldenAngle = Math.PI * (3 - Math.sqrt(5))

export function createGraphLayout(view: TopologyView, { animateOpening = false } = {}) {
  const buckets = new Map<FunctionalZone, Map<string, TopologyNode[]>>()
  for (const node of view.nodes) {
    const zone = node.semantics.functional_zone
    const groups = buckets.get(zone) ?? new Map<string, TopologyNode[]>()
    const rooms = groups.get(node.group_id) ?? []
    rooms.push(node)
    groups.set(node.group_id, rooms)
    buckets.set(zone, groups)
  }
  const peripheral = zoneGroups.flatMap(group => [...group.zones]).filter(zone => zone !== 'Z14' && buckets.has(zone))
  const ring = Math.max(170, peripheral.length * 31, Math.sqrt(view.nodes.length) * 23)
  const nodes = new Map<string, GraphNode>()
  for (const [zone, groups] of buckets) {
    const angle = 2 * Math.PI * peripheral.findIndex(key => key === zone) / Math.max(1, peripheral.length) - Math.PI / 2
    const x = zone === 'Z14' || peripheral.length <= 1 ? 0 : ring * Math.cos(angle)
    const y = zone === 'Z14' || peripheral.length <= 1 ? 0 : ring * Math.sin(angle) * .72
    const entries = [...groups.entries()].sort(([a], [b]) => a.localeCompare(b))
    const largestGroup = Math.max(...entries.map(([, rooms]) => rooms.length))
    const groupSpread = groups.size === 1 ? 0 : Math.min(92, Math.max(34, Math.sqrt(largestGroup) * 23))
    for (const [groupIndex, [, rooms]] of entries.entries()) {
      const groupAngle = angle + 2 * Math.PI * groupIndex / groups.size
      const groupX = x + Math.cos(groupAngle) * groupSpread
      const groupY = y + Math.sin(groupAngle) * groupSpread
      const ordered = [...rooms].sort((a, b) => a.id.localeCompare(b.id, 'en', { numeric: true }))
      for (const [index, node] of ordered.entries()) {
        const spread = 16 * Math.sqrt(index)
        const anchorX = groupX + Math.cos(index * goldenAngle) * spread
        const anchorY = groupY + Math.sin(index * goldenAngle) * spread
        const { type, level } = node.semantics
        const landmark = type === 'entrance' || type === 'corridor' || (type === 'hall' && level === 'open_space') || level === 'functional_block'
        nodes.set(node.id, { ...node, anchorX, anchorY, x: anchorX, y: anchorY, landmark, radius: landmark ? 9 : 5.5 })
      }
    }
  }
  const edges = view.edges.flatMap(edge => edge.route.slice(1).flatMap((to, index): GraphEdge[] => {
    const source = nodes.get(edge.route[index])
    const target = nodes.get(to)
    return source && target && source !== target ? [{ ...edge, source, target }] : []
  }))
  const sameGroup = (edge: GraphEdge) => edge.source.group_id === edge.target.group_id
  const simulation = forceSimulation([...nodes.values()]).stop().velocityDecay(.44)
    .force('repel', forceManyBody<GraphNode>().strength(node => node.landmark ? -115 : -65).distanceMax(125))
    .force('link', forceLink<GraphNode, GraphEdge>(edges.filter(edge => edge.kind === 'access'))
      .distance(edge => sameGroup(edge) ? 42 : 100)
      .strength(edge => sameGroup(edge) ? .28 : .06))
    .force('zone-x', forceX<GraphNode>(node => node.anchorX).strength(.26))
    .force('zone-y', forceY<GraphNode>(node => node.anchorY).strength(.26))
    .force('collide', forceCollide<GraphNode>(node => node.radius + 9).iterations(2))
  simulation.tick(120).alphaDecay(.055).alphaMin(.004).alpha(0)
  const bounds = graphBounds(nodes)
  if (animateOpening) {
    const centerX = bounds.x + bounds.width / 2
    const centerY = bounds.y + bounds.height / 2
    // Start inside the fitted view and let the existing forces separate the nodes.
    for (const node of nodes.values()) {
      node.x = centerX + (node.x - centerX) * .86
      node.y = centerY + (node.y - centerY) * .86
      node.vx = node.vy = 0
    }
    simulation.alpha(.44)
  }
  return { nodes, edges, simulation, bounds }
}

function graphBounds(nodes: Map<string, GraphNode>) {
  const rooms = [...nodes.values()]
  const left = Math.min(-100, ...rooms.map(node => node.x - 52))
  const top = Math.min(-80, ...rooms.map(node => node.y - 28))
  const right = Math.max(100, ...rooms.map(node => node.x + 52))
  const bottom = Math.max(80, ...rooms.map(node => node.y + 35))
  return { x: left, y: top, width: right - left, height: bottom - top }
}
