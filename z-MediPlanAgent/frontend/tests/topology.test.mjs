import assert from 'node:assert/strict'
import test from 'node:test'
import { adaptTopology } from '../src/features/artifacts/topology/topology-adapter.ts'
import { semanticVocabulary, taxonomyVersion, zoneGroups, zoneVisual } from '../src/features/artifacts/topology/topology-taxonomy.ts'
import { outpatientGrossArea, outpatientProgram } from '../src/mocks/outpatient-program.ts'
import { outpatientTopology } from '../src/mocks/outpatient-topology.ts'

const topology = outpatientTopology.value
const pair = (a, b) => JSON.stringify([a, b].sort())

test('all five shared vocabularies and fourteen official zones are supported', () => {
  assert.equal(taxonomyVersion, topology.taxonomy_version)
  assert.deepEqual(Object.keys(semanticVocabulary), ['type', 'level', 'known', 'scope', 'functional_zone'])
  const officialZones = zoneGroups.slice(0, 3).flatMap(group => [...group.zones])
  assert.deepEqual(officialZones, Array.from({ length: 14 }, (_, i) => `Z${String(i + 1).padStart(2, '0')}`))
  assert.equal(new Set(officialZones.map(zone => zoneVisual(zone).color)).size, 14)
  const zones = [...officialZones, 'unknown', 'not_applicable']
  const instances = zones.map((functional_zone, index) => ({
    id: `topology:space:${index + 1}`, node_id: 'space', group_id: 'test-group', name: '测试空间',
    room_id: null, semantics: { type: 'unknown', level: 'unknown', known: 'unknown', scope: 'unknown', functional_zone },
  }))
  const fixture = { ...topology, instances, relations: [], circulation: [], instance_plan: null }
  assert.deepEqual(adaptTopology(fixture).nodes.map(node => node.semantics.functional_zone), zones)
  assert.ok(zones.every(zone => zoneVisual(zone).label))
  assert.throws(() => adaptTopology({ ...fixture, taxonomy_version: '0.0.0' }), /版本/)
})

test('task brief quantities and areas agree with the instance graph', () => {
  const { nodes, edges, flows } = adaptTopology(topology)
  const rows = outpatientProgram.flatMap(group => group.rooms)
  assert.equal(outpatientGrossArea, 4000)
  assert.equal(rows.reduce((total, row) => total + row[4] * row[5], 0), 3024)
  assert.equal(rows.filter(row => row[2] === 'consultation').reduce((total, row) => total + row[4], 0), 32)
  assert.equal(nodes.length, 118)
  assert.equal(new Set(nodes.map(node => node.id)).size, nodes.length)
  for (const [id, , , zone, quantity] of rows) {
    const rooms = nodes.filter(node => node.node_id === id)
    assert.equal(rooms.length, quantity)
    assert.ok(rooms.every(room => room.semantics.functional_zone === zone && room.room_id === id))
  }
  assert.equal(new Set(nodes.filter(node => node.group_id === 'pod-a').map(node => node.semantics.functional_zone)).size, 3)
  assert.equal(edges.length, 132)
  assert.deepEqual([...new Set(edges.map(edge => edge.kind))].sort(), ['access', 'adjacent', 'near', 'separate', 'via'])
  assert.deepEqual([...new Set(flows.map(flow => flow.kind))].sort(), ['clean_supply', 'patient', 'soiled_material', 'staff'])
  const access = new Set(edges.filter(edge => edge.kind === 'access').map(edge => pair(...edge.route)))
  for (const route of [...flows, ...edges.filter(edge => edge.kind === 'via')].map(row => row.route)) {
    assert.ok(route.slice(1).every((id, index) => access.has(pair(route[index], id))))
  }
  const reached = new Set([nodes[0].id])
  for (const id of reached) {
    for (const edge of topology.instance_plan.relations) {
      if (edge.kind !== 'access') continue
      if (id === edge.from_id) reached.add(edge.to_id)
      if (id === edge.to_id) reached.add(edge.from_id)
    }
  }
  assert.equal(reached.size, nodes.length)
})

test('concept-only topology remains readable and repeated rooms need an explicit instance plan', () => {
  const concept = adaptTopology({ ...topology, schema_version: 1, instance_plan: undefined })
  assert.equal(concept.nodes.length, topology.nodes.length)
  assert.equal(concept.edges.length, topology.relations.length)
  const withoutPlan = adaptTopology({ ...topology, instance_plan: null })
  assert.equal(withoutPlan.nodes.length, 118)
  assert.ok(!withoutPlan.edges.some(edge => edge.route.some(id => id.startsWith('brief:consult-'))))
  assert.ok(withoutPlan.edges.some(edge => edge.route.includes('brief:lobby:1')))
  assert.throws(() => adaptTopology({ ...topology, instances: [...topology.instances, topology.instances[0]] }), /重复/)
})
