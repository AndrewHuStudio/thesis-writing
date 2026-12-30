import { taxonomyVersion } from '../features/artifacts/topology/topology-taxonomy.ts'
import type { Circulation, ConceptSpace, FlowKind, InstancePlan, SpaceInstance, SpatialRelation, SpatialTopology, TopologyArtifact } from '../features/artifacts/topology/topology-types.ts'
import { outpatientProgram } from './outpatient-program.ts'

const basisIds = ['mock-design']
const groups = outpatientProgram.map(({ id, name }) => ({ id, name, basis_ids: basisIds }))
const nodes: ConceptSpace[] = outpatientProgram.flatMap(({ id: group_id, scope, rooms }) =>
  rooms.map(([id, name, type, functional_zone, quantity, , , level]) => ({
    id, name, room_id: id, group_id, quantity,
    semantics: { type, level: level ?? 'room', known: 'confirmed', scope, functional_zone }, basis_ids: basisIds,
  })))

const instanceId = (node: string, ordinal = 1) => `brief:${node}:${ordinal}`
const instances: SpaceInstance[] = [...nodes].sort((a, b) => a.id < b.id ? -1 : 1).flatMap(
  ({ id, room_id, group_id, name, semantics, quantity }) => Array.from({ length: quantity ?? 0 }, (_, index) =>
    ({ id: instanceId(id, index + 1), node_id: id, room_id, group_id, name, semantics })),
)
const byNode = new Map(nodes.map(node => [node.id, node]))
const relations: SpatialRelation[] = []
const instancePlan: InstancePlan = {
  relations: [], circulation: [], via: [],
  blocking_questions: ['按实际场地核对疏散距离、净宽、消防分隔与设备运输。'],
}

function relate(kind: SpatialRelation['kind'], from_id: string, to_id: string, via_ids: string[] = []) {
  const id = `relation-${relations.length + 1}`
  relations.push({ id, kind, from_id, to_id, via_ids, basis_ids: basisIds })
  if (kind === 'access' || kind === 'separate') {
    const count = Math.max(byNode.get(from_id)!.quantity!, byNode.get(to_id)!.quantity!)
    for (let ordinal = 1; ordinal <= count; ordinal++) {
      instancePlan.relations.push({
        from_id: instanceId(from_id, Math.min(ordinal, byNode.get(from_id)!.quantity!)),
        to_id: instanceId(to_id, Math.min(ordinal, byNode.get(to_id)!.quantity!)), kind,
      })
    }
  } else if (kind === 'via') {
    instancePlan.via.push({ relation_id: id, route: [from_id, ...via_ids, to_id].map(node => instanceId(node)) })
  }
}

for (const { rooms } of outpatientProgram) {
  for (const [id, , , , , , access] of rooms) if (access) relate('access', id, access)
}
for (const key of ['a', 'b', 'c', 'd']) relate('access', `staff-access-${key}`, `hall-${key}`)
for (const [from, to] of [
  ['specimen', 'sampling'], ['rx-receiving', 'dispensing'], ['therapy-clean', 'therapy-hall'], ['therapy-soiled', 'therapy-hall'],
]) relate('access', from, to)
relate('adjacent', 'main-entry', 'triage')
relate('near', 'waiting', 'exam-wait')
relate('near', 'rx-wait', 'exit')
relate('separate', 'waiting', 'waste-hold')
relate('separate', 'clean-store', 'waste-hold')
relate('via', 'lobby', 'hall-a', ['concourse-a', 'wait-a'])

const flowRows: [FlowKind, string, string[]][] = [
  ['patient', '患者从入口经门厅与分组候诊进入全科诊区。', ['main-entry', 'lobby', 'concourse-a', 'wait-a', 'hall-a']],
  ['patient', '取药后沿回程主廊离开。', ['rx-wait', 'concourse-c', 'exit']],
  ['staff', '医护由独立入口经后勤内廊到达诊区前室。', ['staff-entry', 'service-a', 'staff-access-a', 'hall-a', 'station-a']],
  ['clean_supply', '洁物由补给口经接收间送至治疗洁物间。', ['supply-entry', 'clean-receiving', 'service-a', 'service-b', 'therapy-clean']],
  ['soiled_material', '治疗污物经内廊短程转运、暂存并由服务侧外运。', ['therapy-soiled', 'service-b', 'waste-hold', 'waste-exit']],
]
const circulation: Circulation[] = flowRows.map(([kind, description, route], index) => {
  const id = `flow-${index + 1}`
  instancePlan.circulation.push({ flow_id: id, route: route.map(node => instanceId(node)) })
  return { id, kind, description, route, basis_ids: basisIds }
})

function connectivity(spaces: (ConceptSpace | SpaceInstance)[]) {
  // The mock defines a connected access graph at both scales. Regression tests check that invariant.
  const ids = spaces.map(space => space.id).sort()
  return {
    components: [ids], isolated_node_ids: [], unreachable_node_ids: [],
    entrance_node_ids: spaces.filter(space => space.semantics.type === 'entrance').map(space => space.id).sort(),
  }
}

const routeAssignments = [
  { entrances: ['main-entry', 'exit'], groups: ['arrival', 'pod-a', 'pod-b', 'pod-c', 'pod-d', 'diagnostics', 'therapy', 'medication'] },
  { entrances: ['staff-entry', 'supply-entry', 'waste-exit'], groups: ['staff-support', 'logistics', 'plant'] },
]
const entrances = new Set(routeAssignments.flatMap(row => row.entrances))
const serviceOnly = new Set(['lab-work', 'specimen', 'therapy-clean', 'therapy-soiled', 'rx-receiving'])
const value: SpatialTopology = {
  schema_version: 4, taxonomy_version: taxonomyVersion, brief_revision: 1,
  summary: '约 4,000 m² 综合门诊首层的模拟空间拓扑。',
  groups, nodes, instances, relations, circulation, constraints: [],
  instance_sequences: Object.fromEntries(nodes.map(node => [`brief:${node.id}`, node.quantity!])),
  basis: [{ id: 'mock-design', kind: 'assumption', reference: null, statement: '门诊作战室模拟任务书与流线假设。' }],
  open_questions: instancePlan.blocking_questions,
  instance_plan: instancePlan, connectivity: connectivity(nodes), instance_connectivity: connectivity(instances),
  geometry_readiness: { status: 'blocked', blockers: [{ code: 'open_generation_questions', affected_ids: [] }] },
  entrance_assignments: routeAssignments.map(({ entrances: entrance_node_ids, groups: groupIds }, index) => {
    const assigned = nodes.filter(node => !entrances.has(node.id) &&
      (serviceOnly.has(node.id) ? index === 1 : groupIds.includes(node.group_id)))
    return {
      id: `assignment-${index + 1}`, entrance_node_ids,
      target_node_ids: assigned.map(node => node.id), transit_node_ids: assigned.map(node => node.id), basis_ids: basisIds,
    }
  }),
}

export const outpatientTopology: TopologyArtifact = { id: 'outpatient-4000-topology', mock: true, value }
