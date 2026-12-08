import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import type { TopologyArtifact, TopologyEdge, TopologyNode } from './topology-types'

export type GraphNode = TopologyNode & Required<Pick<SimulationNodeDatum, 'x' | 'y'>> & SimulationNodeDatum & {
  anchorX: number
  anchorY: number
  radius: number
}
export type GraphEdge = TopologyEdge & SimulationLinkDatum<GraphNode> & { source: GraphNode; target: GraphNode }

const centres: Record<TopologyNode['zone'], [number, number]> = {
  circulation: [0, 0], public: [-164, -99], clinical: [164, -99],
  diagnostic: [-170, 88], pharmacy: [170, 88], service: [0, 157],
}
const radii = { hub: 16, entry: 10, room: 7 }
const goldenAngle = Math.PI * (3 - Math.sqrt(5))

// The legacy graph anchors functional zones and relaxes linked, colliding rooms with d3-force.
export function createGraphLayout(artifact: TopologyArtifact) {
  const zoneCounts = new Map<TopologyNode['zone'], number>()
  const nodes = new Map(artifact.nodes.map(node => {
    const index = zoneCounts.get(node.zone) ?? 0
    zoneCounts.set(node.zone, index + 1)
    const [x, y] = centres[node.zone]
    const angle = Math.atan2(y, x) + index * goldenAngle
    const spread = node.level === 'room' ? 42 : 0
    const anchorX = x + Math.cos(angle) * spread
    const anchorY = node.level === 'entry' ? -150 : y + Math.sin(angle) * spread
    const body: GraphNode = { ...node, anchorX, anchorY, x: anchorX, y: anchorY, radius: radii[node.level] }
    return [node.id, body]
  }))
  const edges = artifact.edges.flatMap((edge): GraphEdge[] => {
    const source = nodes.get(edge.from)
    const target = nodes.get(edge.to)
    return source && target && source !== target ? [{ ...edge, source, target }] : []
  })
  const simulation = forceSimulation([...nodes.values()]).stop().velocityDecay(.44)
    .force('repel', forceManyBody<GraphNode>().strength(node => node.level === 'hub' ? -300 : -155).distanceMax(270))
    .force('link', forceLink<GraphNode, GraphEdge>(edges.filter(edge => edge.kind !== 'separated'))
      .distance(edge => edge.source.zone === edge.target.zone ? 62 : 128)
      .strength(edge => edge.source.zone === edge.target.zone ? .19 : .06))
    .force('zone-x', forceX<GraphNode>(node => node.anchorX).strength(node => node.level === 'room' ? .33 : .58))
    .force('zone-y', forceY<GraphNode>(node => node.anchorY).strength(node => node.level === 'room' ? .33 : .58))
    .force('collide', forceCollide<GraphNode>(node => node.level === 'room' ? 31 : 44).iterations(2))
  simulation.tick(150).alphaDecay(.055)
  return { nodes, edges, simulation }
}

export function graphBounds(nodes: Map<string, GraphNode>) {
  const rooms = [...nodes.values()]
  const left = Math.min(-230, ...rooms.map(node => node.x - 49))
  const top = Math.min(-161, ...rooms.map(node => node.y - 26))
  const right = Math.max(230, ...rooms.map(node => node.x + 49))
  const bottom = Math.max(169, ...rooms.map(node => node.y + 32))
  return { x: left, y: top, width: right - left, height: bottom - top }
}
