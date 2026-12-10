import type { AnswerSuggestion } from '../features/answer/answer-types'
import type { Message } from '../features/chat/runEvents'
import { designStudySources } from './answer-sources'
import { outpatientTopology } from './outpatient-topology'

const focusOptions = {
  plan: {
    title: '约 3,000 m² 医院门诊设计策划',
    intro: '我会用约 3,000 m² 的单层门诊演示从资料研究、需求策划到平面组织与拓扑复核的过程。',
    priority: '先以主廊两侧的诊疗与医技布局形成两套平面草案，再对比患者折返、采样到达及取药排队的影响。',
    followUp: {
      id: 'plan-options', label: '推敲两套门诊平面组织方案',
      prompt: '请沿用这轮约 3,000 m² 门诊的任务书与空间拓扑，比较主廊式和双组团式平面，说明患者折返、共享设施及扩展性差异。',
    },
  },
  brief: {
    title: '约 3,000 m² 医院门诊设计任务书',
    intro: '我会用约 3,000 m² 的单层门诊演示如何从规范与案例研究形成任务书，再用拓扑关系复核空间配置。',
    priority: '优先确认门诊量、运行时段及专科共享设施，随后把分区额度逐项拆为房间数量、净面积、设备条件与相邻要求。',
    followUp: {
      id: 'room-program', label: '细化各分区的房间清单',
      prompt: '请把这轮约 3,000 m² 门诊任务书细化为可核对的房间表，列出数量、单间净面积、共享条件和待确认设备参数。',
    },
  },
  review: {
    title: '约 3,000 m² 医院门诊方案复核',
    intro: '我会以约 3,000 m² 的示例方案演示复核，先列出可能的流线冲突，再用面积表和关系图说明调整依据。',
    priority: '先排查原示例中的取药回流和公共候诊穿越，然后复查实际方案的交叉点、无障碍路径与设备搬运条件。',
    followUp: {
      id: 'route-audit', label: '复核患者与后勤的交叉点',
      prompt: '请用当前门诊拓扑列出患者、医护和物资路径可能发生的交叉点，区分图上已排查的关系和仍须在平面中核对的条件。',
    },
  },
} satisfies Record<string, { title: string; intro: string; priority: string; followUp: AnswerSuggestion }>

const program = [
  ['公共接待与候诊', 420, '预检分诊、导引、公共与分组候诊'],
  ['门诊诊疗', 840, '诊室组团、治疗处置、诊区工作位'],
  ['门诊药房', 168, '取药窗口、配药、药品储存'],
  ['检查与医技辅助', 378, '采样、检查及其专属等候'],
  ['医辅及其他支持', 294, '工作人员用房、洁污暂存和配套'],
] as const
const grossArea = 3000
const netArea = program.reduce((total, [, area]) => total + area, 0)
const areaText = (area: number) => area.toLocaleString('en-US')
const shareFormat = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 })
const areaRows = program.map(([name, area, rooms]) => `| ${name} | ${area} | ${shareFormat.format(area / netArea)} | ${rooms} |`).join('\n')

export function designStudy(message: Message) {
  const text = message.text
  if (!/门诊/u.test(text)) return
  const baseline = /(?:3[,，]?000\s*(?:㎡|m\s*(?:²|2)|平方米|平米)|三千平方米)/iu.test(text)
  const sitePlan = /场地|红线|退线|设计[^。！？\n]*门诊平面/u.test(text) && /平面/u.test(text)
  if (!baseline && !sitePlan) return
  const opening = text.split(/[。！？\n]/u)[0]
  const focus: keyof typeof focusOptions = /优化|审阅|审查|复核/u.test(opening) ? 'review' :
    /任务书/u.test(opening) ? 'brief' : 'plan'
  const option = focusOptions[focus]
  return {
    focus,
    intro: option.intro,
    areaSummary: `示例净面积合计 ${areaText(netArea)} m²，余 ${areaText(grossArea - netArea)} m² 为交通、墙柱及其他非净面积预留。`,
    sources: designStudySources,
    topology: outpatientTopology,
    suggestions: [
      option.followUp,
      { id: 'design-inputs', label: '整理需确认的项目条件', prompt: '请结合本轮面积表和拓扑草案，整理还需由院方确认的科室配置、峰值需求、入口和后勤条件。' },
    ] satisfies AnswerSuggestion[],
    body: `## ${option.title}

本轮为 **Mock 设计演示**。暂按约 3,000 m² 地上建筑面积、单层综合门诊和若干可共享诊疗组团开展策划。科室组合、峰值到诊量、场地边界及出入口位置均待院方确认。

### 1. 功能配置与资料依据

入口侧先设置导引和预检分诊。按门诊部用房条文{{cite:gb51039-outpatient}}，将公共服务、诊疗、医辅工作和交通空间分别落实到任务书，再用英国 NHS 的门诊部设计指引{{cite:nhs-hbn12}}对照门诊服务环节和配套空间。国外指引供组织比较，项目适用要求以当地正式文件为准。

### 2. 案例比较与诊区策略

| 对照案例 | 公开资料中的做法 | 对本模拟方案的启发 |
| --- | --- | --- |
| Strada 门诊中心 | 中央门厅、接待和候诊由多个诊疗单元共用 | 主入口设统一导引，各诊区补充分组候诊 |
| Parkland Moody、康涅狄格大学门诊中心 | 设计方介绍了模块化诊疗空间 | 先定义可重复诊室组团，再为专科例外保留调整余量 |
| VA Kernersville 门诊中心 | 门厅与联系多个候诊区的主通道相交 | 用清晰的主廊串联各组团，并为候诊留出独立停留区 |

由共用接待的 Strada{{cite:strada}}出发，结合两个模块化案例{{cite:parkland,uconn}}，建议把空间划分为可共享的公共与医技设施，以及可重复的诊疗组团。VA Kernersville{{cite:va-kernersville}}提供了主廊组织的对照，也提示需要在实际图纸上检查候诊溢出与交叉口视线。

### 3. 任务书与初步面积策划

| 功能分区 | 净面积（m²） | 净面积占比 | 拟配置空间 |
| --- | ---: | ---: | --- |
${areaRows}
| **净面积合计** | **${areaText(netArea)}** | **100%** | 模拟策划值 |

净面积为 **${areaText(netArea)} m²**，建筑面积与净面积之间暂留 **${grossArea - netArea} m²**，用于公共交通、墙柱、竖井及其它非净面积项目。公共候诊计入净面积，公共主廊计入非净面积，避免重复计算。诊疗区可先用 **24 间普通诊室 × 16 m² = 384 m²** 验算，再以余额配治疗、处置和诊区支持用房。诊室数量和单间面积均为演示假设，需结合设备与运营复核。

### 4. 交通组织与空间关系

- **患者路径**由入口经导引或预检进入候诊，再到诊室、检查或取药。寻路研究{{cite:devlin-wayfinding}}提示，平面构型和可见线索会共同影响定位。可让主廊交叉点直视诊区入口，并将药房排队区移至主线之外。
- **医护与物资路径**通过后勤走廊服务治疗处置与配药区。结合门诊中心设计核对表{{cite:chd-clinic}}，后续应分别标出医护到达、洁物补给和污物回收路线，逐处核对与公众流线的交叉。
- **候诊与诊疗环境**可参考诊所循证设计专著和医疗环境研究{{cite:devlin-book,ulrich-2008}}，把视听隐私、日光、视景与噪声列为后续方案比选指标。临床服务条件明确后，再核对需独立候诊的专科和可共用的设施。

### 5. 模拟复核与设计策略

拓扑图从任务书抽取代表性空间实例，表达通行、建议邻近、医护通行和避免直接连通四类关系。依据入口组织条文{{cite:gb51039-outpatient}}，将预检分诊直接联系主入口，并在示例图中将污物暂存与公共候诊之间标为避免直连。图上的连通性校验只覆盖这些模拟关系。实际净宽、疏散距离、无障碍和设备搬运仍须凭场地与图纸查验。

**本入口建议**　${option.priority}`,
  }
}
export type DesignStudy = NonNullable<ReturnType<typeof designStudy>>
