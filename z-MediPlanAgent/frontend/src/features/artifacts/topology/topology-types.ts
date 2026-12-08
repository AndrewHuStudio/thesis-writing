export const topologyZones = {
  circulation: { label: '公共交通', color: '#657d92' },
  public: { label: '公共服务', color: '#8c72a9' },
  clinical: { label: '门诊诊疗', color: '#5a86a2' },
  diagnostic: { label: '检查医技', color: '#518a80' },
  pharmacy: { label: '门诊药房', color: '#a48156' },
  service: { label: '医辅后勤', color: '#7b8a55' },
} as const

export type TopologyNode = {
  id: string
  label: string
  zone: keyof typeof topologyZones
  level: 'hub' | 'entry' | 'room'
}
export const relationLabels = { access: '通行', nearby: '建议邻近', staff: '医护通行', separated: '避免直接连通' } as const

export type TopologyEdge = {
  from: string
  to: string
  kind: keyof typeof relationLabels
}
export type TopologyArtifact = {
  id: string
  nodes: TopologyNode[]
  edges: TopologyEdge[]
}
