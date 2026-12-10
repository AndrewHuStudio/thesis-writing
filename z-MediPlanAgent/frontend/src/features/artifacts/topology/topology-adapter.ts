import { semanticVocabulary, taxonomyVersion } from './topology-taxonomy.ts'
import type { SpaceSemantics } from './topology-taxonomy.ts'
import type { SpatialTopology, TopologyEdge, TopologyView } from './topology-types.ts'

const semanticFields = Object.keys(semanticVocabulary) as (keyof SpaceSemantics)[]

export function adaptTopology(value: SpatialTopology): TopologyView {
  if (![1, 2, 3, 4].includes(value.schema_version) || value.taxonomy_version !== taxonomyVersion) {
    throw new Error('暂不支持此空间拓扑版本。')
  }

  const concepts = value.schema_version === 1
  const instances = concepts ? value.nodes.map(({ id, room_id, group_id, name, semantics }) =>
    ({ id, node_id: id, room_id, group_id, name, semantics })) : value.instances
  const idsByConcept = new Map<string, string[]>()
  const names = new Map<string, string[]>()
  const instanceIds = new Set<string>()
  for (const room of instances) {
    if (instanceIds.has(room.id)) throw new Error(`空间实例 ID 重复：${room.id}`)
    instanceIds.add(room.id)
    const ids = idsByConcept.get(room.node_id) ?? []
    ids.push(room.id)
    idsByConcept.set(room.node_id, ids)
    const matchingNames = names.get(room.name) ?? []
    matchingNames.push(room.id)
    names.set(room.name, matchingNames)
    for (const field of semanticFields) {
      if (room.semantics[field] !== 'unknown' && !Object.hasOwn(semanticVocabulary[field], room.semantics[field])) {
        throw new Error(`无效空间语义：${field} / ${room.semantics[field]}`)
      }
    }
  }

  // In the absence of a room-level plan, a conceptual relation only identifies specific rooms
  // when each participating concept has exactly one instance.
  function resolveRoute(conceptIds: string[]) {
    const candidates = conceptIds.map(id => idsByConcept.get(id))
    return candidates.every(ids => ids?.length === 1) ? candidates.map(ids => ids![0]) : undefined
  }

  const plan = 'instance_plan' in value ? value.instance_plan : undefined
  const edges: TopologyEdge[] = plan?.relations.map(({ from_id, to_id, kind }) =>
    ({ id: `${kind}/${from_id}/${to_id}`, kind, route: [from_id, to_id] })) ?? []
  const explicitVia = new Set(plan?.via.map(row => row.relation_id))
  for (const relation of value.relations) {
    const { id, kind, from_id, to_id, via_ids } = relation
    if (plan && (kind === 'access' || kind === 'separate' || explicitVia.has(id))) continue
    const route = resolveRoute([from_id, ...via_ids, to_id])
    if (route) edges.push({ id, kind, route })
  }
  for (const [index, row] of (plan?.via ?? []).entries()) {
    edges.push({ id: `${row.relation_id}/${index}`, kind: 'via', route: row.route })
  }

  const flowKinds = new Map(value.circulation.map(flow => [flow.id, flow.kind]))
  const flows = plan ? plan.circulation.map(({ flow_id, route }) =>
    ({ id: flow_id, kind: flowKinds.get(flow_id)!, route })) : value.circulation.flatMap(flow => {
    const route = resolveRoute(flow.route)
    return route ? [{ ...flow, route }] : []
  })
  if (edges.some(edge => edge.route.some(id => !instanceIds.has(id))) ||
      flows.some(flow => !flow.kind || flow.route.some(id => !instanceIds.has(id)))) {
    throw new Error('空间拓扑包含无效的关系或流线引用。')
  }

  const numberedLabels = new Map<string, string>()
  if (!concepts) for (const [name, ids] of names) {
    if (ids.length < 2) continue
    ids.sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))
    ids.forEach((id, index) => numberedLabels.set(id, `${name} ${String(index + 1).padStart(2, '0')}`))
  }
  return {
    nodes: instances.map(room => ({
      ...room,
      label: numberedLabels.get(room.id) ?? room.name,
    })),
    edges,
    flows,
  }
}
