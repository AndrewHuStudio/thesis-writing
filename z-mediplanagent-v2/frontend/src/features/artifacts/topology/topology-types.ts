import type { SpaceSemantics } from './topology-taxonomy.ts'

export type RelationKind = 'access' | 'adjacent' | 'near' | 'via' | 'separate'
export type FlowKind = 'patient' | 'staff' | 'clean_supply' | 'soiled_material' | 'emergency' | 'other'

type Space = { name: string; room_id: string | null; group_id: string; semantics: SpaceSemantics }
export type ConceptSpace = Space & { id: string; quantity: number | null; basis_ids: string[] }
export type SpaceInstance = Space & { id: string; node_id: string }
export type FunctionalGroup = { id: string; name: string; basis_ids: string[] }
export type SpatialRelation = {
  id: string; from_id: string; to_id: string; kind: RelationKind; via_ids: string[]; basis_ids: string[]
}
export type Circulation = { id: string; kind: FlowKind; description: string; route: string[]; basis_ids: string[] }

type Connectivity = {
  components: string[][]; isolated_node_ids: string[]; entrance_node_ids: string[]; unreachable_node_ids: string[] | null
}
export type InstancePlan = {
  relations: { from_id: string; to_id: string; kind: 'access' | 'separate' }[]
  circulation: { flow_id: string; route: string[] }[]
  via: { relation_id: string; route: string[] }[]
  blocking_questions: string[]
}

type TopologyBase = {
  taxonomy_version: string
  brief_revision: number
  summary: string
  groups: FunctionalGroup[]
  nodes: ConceptSpace[]
  relations: SpatialRelation[]
  circulation: Circulation[]
  constraints: {
    id: string; kind: 'access' | 'circulation' | 'separation' | 'adjacency' | 'site' | 'other'
    priority: 'hard' | 'preferred' | 'provisional'
    entity_ids: string[]; description: string; applies_when: string; basis_ids: string[]
  }[]
  basis: {
    id: string
    kind: 'brief_room' | 'brief_requirement' | 'brief_relationship' | 'professional_evidence' | 'design_judgment' | 'assumption'
    reference: string | null; statement: string
  }[]
  open_questions: string[]
}

type WithInstances = { instances: SpaceInstance[]; instance_sequences: Record<string, number>; connectivity: Connectivity }
type WithPlan = {
  instance_plan: InstancePlan | null
  instance_connectivity: Connectivity | null
  geometry_readiness: { status: 'ready' | 'blocked'; blockers: { code: string; affected_ids: string[] }[] }
}
export type SpatialTopology = TopologyBase & (
  { schema_version: 1 } |
  ({ schema_version: 2 } & WithInstances) |
  ({ schema_version: 3 } & WithInstances & WithPlan) |
  ({ schema_version: 4; entrance_assignments: {
    id: string; entrance_node_ids: string[]; target_node_ids: string[]; transit_node_ids: string[]; basis_ids: string[]
  }[] } & WithInstances & WithPlan)
)

export type TopologyArtifact = { id: string; mock?: true; value: SpatialTopology }

export type TopologyNode = SpaceInstance & { label: string }
export type TopologyEdge = { id: string; kind: RelationKind; route: string[] }
export type TopologyView = {
  nodes: TopologyNode[]
  edges: TopologyEdge[]
  flows: { id: string; kind: FlowKind; route: string[] }[]
}
