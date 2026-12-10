import { designStudySources } from './answer-sources'
import { outpatientTopology } from './outpatient-topology'

export const outpatientStudy = {
  intro: '我会结合医疗建筑规范和同类案例，整理门诊任务书、空间关系和流线，再复核设计条件。',
  sources: designStudySources,
  topology: outpatientTopology,
}

const program = [
  ['公共接待与候诊', 420, '预检分诊、导引、公共与分组候诊'],
  ['门诊诊疗', 840, '诊室组团、治疗处置、诊区工作位'],
  ['门诊药房', 168, '取药窗口、配药、药品储存'],
  ['检查与医技辅助', 378, '采样、检查及其专属等候'],
  ['医辅及其他支持', 294, '工作人员用房、洁污暂存和配套'],
] as const
const baselineArea = 3000
const areaText = (area: number) => area.toLocaleString('en-US')
const shareFormat = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 })

export function designStudyBody(confirmation: string, grossArea = baselineArea) {
  const ratio = grossArea / baselineArea
  const scaledProgram = program.map(([name, area, rooms]) => ({ name, area: Math.round(area * ratio), rooms }))
  const netArea = scaledProgram.reduce((total, space) => total + space.area, 0)
  const areaRows = scaledProgram.map(({ name, area, rooms }) =>
    `| ${name} | ${areaText(area)} | ${shareFormat.format(area / netArea)} | ${rooms} |`).join('\n')
  const rooms = Math.round(24 * ratio)
  return `## 约 ${areaText(grossArea)} m² 医院门诊设计策划

本轮为 **Mock 设计演示**。按已提交的建设规模和模拟场地条件编制示例，实际运营条件及出入口仍待核实。

${confirmation}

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

净面积为 **${areaText(netArea)} m²**，建筑面积与净面积之间暂留 **${areaText(grossArea - netArea)} m²**，用于公共交通、墙柱、竖井及其它非净面积项目。公共候诊计入净面积，公共主廊计入非净面积，避免重复计算。诊疗区可先用 **${rooms} 间普通诊室 × 16 m² = ${areaText(rooms * 16)} m²** 验算，再以余额配治疗、处置和诊区支持用房。诊室数量和单间面积均为演示假设，需结合设备与运营复核。

### 4. 交通组织与空间关系

- **患者路径**由入口经导引或预检进入候诊，再到诊室、检查或取药。寻路研究{{cite:devlin-wayfinding}}提示，平面构型和可见线索会共同影响定位。可让主廊交叉点直视诊区入口，并将药房排队区移至主线之外。
- **医护与物资路径**按本轮确认的后勤流线条件复核治疗处置与配药区的联系。结合门诊中心设计核对表{{cite:chd-clinic}}，后续应分别标出医护到达、洁物补给和污物回收路线，逐处核对与公众流线的交叉。
- **候诊与诊疗环境**可参考诊所循证设计专著和医疗环境研究{{cite:devlin-book,ulrich-2008}}，把视听隐私、日光、视景与噪声列为后续方案比选指标。临床服务条件明确后，再核对需独立候诊的专科和可共用的设施。

### 5. 模拟复核与设计策略

拓扑图从任务书抽取代表性空间实例，表达通行、建议邻近、医护通行和避免直接连通四类关系。依据入口组织条文{{cite:gb51039-outpatient}}，将预检分诊直接联系主入口，并在示例图中将污物暂存与公共候诊之间标为避免直连。图上的连通性校验只覆盖这些模拟关系。实际净宽、疏散距离、无障碍和设备搬运仍须凭场地与图纸查验。

**下一步**　结合实际平面比较主廊式与分组候诊式布局，并核对取药回流、共享设施到达距离及后勤交叉点。`
}
