import type { FunctionalZone, SpaceSemantics } from '../features/artifacts/topology/topology-taxonomy.ts'

export const outpatientGrossArea = 4000

type ProgramRow = [
  id: string, name: string, type: SpaceSemantics['type'], zone: FunctionalZone,
  quantity: number, unitArea: number, access: string | null, level?: SpaceSemantics['level'],
]
type ProgramGroup = {
  id: string; name: string; scope: SpaceSemantics['scope']; rooms: ProgramRow[]
}

export const outpatientProgram: ProgramGroup[] = [
  { id: 'arrival', name: '到达与公共服务', scope: 'shared_public_service', rooms: [
    ['main-entry', '主要入口', 'entrance', 'Z14', 1, 20, 'lobby'],
    ['lobby', '门诊大厅', 'hall', 'Z14', 1, 145, 'concourse-a', 'open_space'],
    ['concourse-a', '公共主廊 A 段', 'corridor', 'Z14', 1, 100, 'concourse-b'],
    ['concourse-b', '公共主廊 B 段', 'corridor', 'Z14', 1, 100, null],
    ['concourse-c', '公共主廊 C 段', 'corridor', 'Z14', 1, 90, 'concourse-b'],
    ['exit', '门诊回程出口', 'entrance', 'Z14', 1, 16, 'concourse-c'],
    ['lift', '客梯与楼梯厅', 'vertical_core', 'Z14', 1, 40, 'concourse-b', 'core_block'],
    ['info', '咨询导引台', 'service', 'Z01', 1, 14, 'lobby', 'semi_open_space'],
    ['registration', '挂号收费室', 'registration', 'Z01', 2, 16, 'lobby'],
    ['triage', '预检分诊台', 'triage', 'Z01', 1, 14, 'lobby', 'semi_open_space'],
    ['waiting', '公共候诊', 'hall', 'Z01', 1, 82, 'concourse-a', 'open_space'],
    ['wc', '公共卫生间', 'toilet', 'Z01', 2, 29, 'concourse-b'],
    ['accessible-wc', '无障碍卫生间', 'toilet', 'Z01', 2, 8, 'concourse-b'],
    ['family', '母婴室', 'service', 'Z01', 1, 12, 'waiting'],
  ] },
  ...[
    ['a', '全科', 'concourse-a', 'service-a'], ['b', '内科', 'concourse-a', 'service-a'],
    ['c', '外科', 'concourse-b', 'service-b'], ['d', '专科', 'concourse-c', 'service-b'],
  ].map(([key, name, publicAccess, serviceAccess]): ProgramGroup => ({
    id: `pod-${key}`, name: `${name}诊区`, scope: 'outpatient', rooms: [
      [`wait-${key}`, `${name}分组候诊`, 'hall', 'Z01', 1, 42, publicAccess, 'open_space'],
      [`hall-${key}`, `${name}诊区内廊`, 'corridor', 'Z02', 1, 47, `wait-${key}`],
      [`consult-${key}`, `${name}诊室`, 'consultation', 'Z02', 8, 16, `hall-${key}`],
      [`station-${key}`, `${name}诊区护士站`, 'nurse_station', 'Z02', 1, 13, `hall-${key}`, 'semi_open_space'],
      [`treat-${key}`, `${name}诊区处置室`, 'treatment', 'Z04', 1, 22, `hall-${key}`],
      [`staff-access-${key}`, `${name}诊区医护前室`, 'vestibule', 'Z02', 1, 8, serviceAccess],
    ],
  })),
  { id: 'diagnostics', name: '共享检查检验', scope: 'shared_medical_technical', rooms: [
    ['exam-wait', '医技候诊', 'hall', 'Z03', 1, 43, 'concourse-b', 'open_space'],
    ['exam-hall', '医技内廊', 'corridor', 'Z03', 1, 37, 'exam-wait'],
    ['sampling', '门诊采样室', 'laboratory', 'Z03', 2, 15, 'exam-hall'],
    ['specimen', '标本接收室', 'laboratory', 'Z03', 1, 14, 'lab-work'],
    ['lab-work', '检验工作室', 'laboratory', 'Z03', 1, 55, 'service-b'],
    ['ultrasound', '超声检查室', 'imaging', 'Z03', 2, 23, 'exam-hall'],
    ['ecg', '心电检查室', 'examination', 'Z03', 2, 16, 'exam-hall'],
    ['exam-support', '医技准备室', 'patient_preparation', 'Z03', 1, 18, 'exam-hall'],
  ] },
  { id: 'therapy', name: '共享治疗与处置', scope: 'outpatient', rooms: [
    ['therapy-hall', '治疗单元内廊', 'corridor', 'Z04', 1, 42, 'concourse-c'],
    ['infusion', '输液治疗室', 'treatment', 'Z04', 2, 49, 'therapy-hall'],
    ['dressing', '换药室', 'treatment', 'Z04', 2, 20, 'therapy-hall'],
    ['observation', '门诊短时观察室', 'observation', 'Z04', 1, 32, 'therapy-hall'],
    ['therapy-station', '治疗护士站', 'nurse_station', 'Z04', 1, 15, 'therapy-hall', 'semi_open_space'],
    ['therapy-clean', '治疗洁物间', 'storage', 'Z04', 1, 12, 'service-b'],
    ['therapy-soiled', '治疗污物间', 'waste_handling', 'Z04', 1, 10, 'service-b'],
  ] },
  { id: 'medication', name: '门诊药房', scope: 'outpatient', rooms: [
    ['rx-wait', '药房等候区', 'hall', 'Z05', 1, 37, 'concourse-c', 'open_space'],
    ['rx-counter', '取药窗口', 'pharmacy_counter', 'Z05', 2, 11, 'rx-wait', 'semi_open_space'],
    ['dispensing', '门诊调剂室', 'medication_preparation', 'Z05', 1, 55, 'rx-counter'],
    ['rx-storage', '药品储藏室', 'storage', 'Z05', 2, 23, 'dispensing'],
    ['rx-receiving', '药品接收间', 'pharmacy', 'Z05', 1, 17, 'service-b'],
  ] },
  { id: 'staff-support', name: '医护办公与生活支持', scope: 'institutional_operations', rooms: [
    ['office', '医护办公室', 'office', 'Z11', 2, 22, 'service-a'],
    ['conference', '医护交班室', 'conference', 'Z11', 1, 23, 'service-a'],
    ['locker', '医护更衣室', 'staff_support', 'Z11', 2, 20, 'service-a'],
    ['staff-rest', '医护休息室', 'staff_support', 'Z11', 1, 23, 'service-a'],
  ] },
  { id: 'logistics', name: '后勤补给与处置', scope: 'institutional_operations', rooms: [
    ['staff-entry', '医护入口', 'entrance', 'Z14', 1, 14, 'service-a'],
    ['supply-entry', '洁物补给口', 'entrance', 'Z14', 1, 14, 'clean-receiving'],
    ['waste-exit', '污物外运口', 'entrance', 'Z14', 1, 14, 'waste-hold'],
    ['service-a', '后勤内廊 A 段', 'corridor', 'Z12', 1, 62, 'service-b'],
    ['service-b', '后勤内廊 B 段', 'corridor', 'Z12', 1, 65, null],
    ['clean-receiving', '洁物接收间', 'sterile_supply', 'Z12', 1, 20, 'service-a'],
    ['clean-store', '洁物储藏室', 'sterile_supply', 'Z12', 1, 22, 'clean-receiving'],
    ['waste-hold', '污物暂存间', 'waste_handling', 'Z12', 1, 21, 'service-b'],
    ['general-store', '周转物资库', 'storage', 'Z12', 2, 18, 'service-a'],
    ['janitor', '保洁工具间', 'auxiliary_room', 'Z12', 2, 9, 'service-b'],
    ['service-lift', '后勤梯厅', 'vertical_core', 'Z12', 1, 25, 'service-a', 'core_block'],
  ] },
  { id: 'plant', name: '设备与运行管理', scope: 'institutional_operations', rooms: [
    ['power', '配电间', 'equipment_room', 'Z13', 1, 30, 'service-b'],
    ['mechanical', '通风空调机房', 'building_services', 'Z13', 1, 55, 'service-b'],
    ['it', '弱电设备间', 'building_control', 'Z13', 1, 18, 'service-a'],
  ] },
]
