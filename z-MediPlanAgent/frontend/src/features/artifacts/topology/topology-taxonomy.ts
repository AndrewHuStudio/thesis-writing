import taxonomy from '../../../../../../m-MediGraph/datasets/taxonomy.json' with { type: 'json' }

export const taxonomyVersion = taxonomy.version

export type FunctionalZone = keyof typeof taxonomy.functional_zones
export type SpaceSemantics = {
  type: keyof typeof taxonomy.space_types
  level: keyof typeof taxonomy.levels | 'unknown'
  known: keyof typeof taxonomy.function_confirmation
  scope: keyof typeof taxonomy.business_scopes
  functional_zone: FunctionalZone
}

export const semanticVocabulary = {
  type: taxonomy.space_types,
  level: taxonomy.levels,
  known: taxonomy.function_confirmation,
  scope: taxonomy.business_scopes,
  functional_zone: taxonomy.functional_zones,
}

const colors = {
  Z01: '#80649f', Z02: '#407aa4', Z03: '#37847b', Z04: '#b06056', Z05: '#a2783e',
  Z06: '#ab4265', Z07: '#5d773b', Z08: '#4568ad', Z09: '#3d7f9a', Z10: '#885451',
  Z11: '#86649c', Z12: '#758546', Z13: '#887456', Z14: '#596f84',
  unknown: '#818894', not_applicable: '#99958e',
} satisfies Record<FunctionalZone, string>

export const zoneGroups = [
  { label: '普通门诊核心功能', zones: ['Z01', 'Z02', 'Z03', 'Z04', 'Z05'] },
  { label: '独立医疗业务功能', zones: ['Z06', 'Z07', 'Z08', 'Z09', 'Z10'] },
  { label: '建筑共享与运行保障功能', zones: ['Z11', 'Z12', 'Z13', 'Z14'] },
  { label: '其他空间', zones: ['unknown', 'not_applicable'] },
] as const satisfies readonly { label: string; zones: readonly FunctionalZone[] }[]

export function zoneVisual(zone: FunctionalZone) {
  return { label: taxonomy.functional_zones[zone].label, color: colors[zone] }
}
