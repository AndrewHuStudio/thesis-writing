import type { TopologyArtifact, TopologyEdge, TopologyNode } from '../features/artifacts/topology/topology-types'

function node(id: string, label: string, zone: TopologyNode['zone'], level: TopologyNode['level'] = 'room'): TopologyNode {
  return { id, label, zone, level }
}

function edges(from: string, to: string[], kind: TopologyEdge['kind'] = 'access'): TopologyEdge[] {
  return to.map(target => ({ from, to: target, kind }))
}

export const outpatientTopology: TopologyArtifact = {
  id: 'outpatient-3000-topology',
  nodes: [
    node('spine', '公共主廊', 'circulation', 'hub'),
    node('entrance', '主要入口', 'circulation', 'entry'),
    node('exit', '返程出口', 'circulation'),
    node('waiting', '公共候诊', 'public', 'hub'),
    node('triage', '预检分诊', 'public'),
    node('register', '挂号与导引', 'public'),
    node('clinics', '诊疗组团', 'clinical', 'hub'),
    node('consult-a', '诊室 A-01', 'clinical'),
    node('consult-b', '诊室 B-01', 'clinical'),
    node('treatment', '治疗处置', 'clinical'),
    node('diagnostic', '医技等候', 'diagnostic', 'hub'),
    node('collection', '采样室', 'diagnostic'),
    node('imaging', '检查室', 'diagnostic'),
    node('pharmacy', '门诊药房', 'pharmacy', 'hub'),
    node('pickup', '取药窗口', 'pharmacy'),
    node('dispense', '配药工作区', 'pharmacy'),
    node('staff', '后勤走廊', 'service', 'hub'),
    node('supply', '洁物储存', 'service'),
    node('used', '污物暂存', 'service'),
  ],
  edges: [
    ...edges('entrance', ['spine', 'triage']),
    ...edges('spine', ['waiting', 'clinics', 'diagnostic', 'pharmacy', 'exit']),
    ...edges('waiting', ['triage', 'register']),
    ...edges('triage', ['register'], 'nearby'),
    ...edges('clinics', ['consult-a', 'consult-b', 'treatment']),
    ...edges('diagnostic', ['collection', 'imaging']),
    ...edges('pharmacy', ['pickup']),
    ...edges('pickup', ['exit'], 'nearby'),
    ...edges('staff', ['treatment', 'dispense', 'supply', 'used'], 'staff'),
    ...edges('used', ['waiting'], 'separated'),
  ],
}
