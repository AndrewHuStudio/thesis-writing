import { designStudySources } from './answer-sources'
import { outpatientTopology } from './outpatient-topology'
import { outpatientGrossArea, outpatientProgram } from './outpatient-program.ts'
import { zoneGroups, zoneVisual } from '../features/artifacts/topology/topology-taxonomy.ts'

export const outpatientStudy = {
  intro: '我会结合医疗建筑规范和同类案例，整理门诊任务书、空间关系和流线，再复核设计条件。',
  sources: designStudySources,
  topology: outpatientTopology,
}

const rooms = outpatientProgram.flatMap(group => group.rooms)
const program = zoneGroups.flatMap(group => group.zones.flatMap(zone => {
  const rows = rooms.filter(room => room[3] === zone)
  return rows.length ? [{
    name: zoneVisual(zone).label,
    count: rows.reduce((sum, row) => sum + row[4], 0),
    area: rows.reduce((sum, row) => sum + row[4] * row[5], 0),
    rooms: rows.slice(0, 3).map(row => row[1]).join('、'),
  }] : []
}))
const areaText = (area: number) => area.toLocaleString('en-US')

export function designStudyBody(confirmation: string) {
  const programmedArea = program.reduce((total, space) => total + space.area, 0)
  const spaceCount = program.reduce((total, space) => total + space.count, 0)
  const consultRows = rooms.filter(row => row[2] === 'consultation')
  const consultCount = consultRows.reduce((sum, row) => sum + row[4], 0)
  const consultArea = consultRows.reduce((sum, row) => sum + row[4] * row[5], 0)
  const areaRows = program.map(({ name, count, area, rooms: examples }) =>
    `| ${name} | ${count} | ${areaText(area)} | ${examples}等 |`).join('\n')
  return `## 约 ${areaText(outpatientGrossArea)} m² 综合门诊首层任务书

本轮为 **Mock 设计演示**。下表与图谱共用一份模拟首层房间清单，实际运营条件及出入口仍待核实。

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

| 功能分区 | 空间数 | 策划面积（m²） | 典型空间 |
| --- | ---: | ---: | --- |
${areaRows}
| **已列空间合计** | **${spaceCount}** | **${areaText(programmedArea)}** | 与图谱实例一致 |

已列空间含公共主廊、诊区内廊及后勤内廊，占 **${areaText(programmedArea)} m²**。余下 **${areaText(outpatientGrossArea - programmedArea)} m²** 为墙柱、未列竖井及方案调整预留。全科、内科、外科和专科诊区共 **${consultCount} 间诊室**，合计 **${areaText(consultArea)} m²**。房间面积需结合设备与运营复核。

### 4. 交通组织与空间关系

- **患者路径**由入口经导引或预检进入候诊，再到诊室、检查或取药。寻路研究{{cite:devlin-wayfinding}}提示，平面构型和可见线索会共同影响定位。可让主廊交叉点直视诊区入口，并将药房排队区移至主线之外。
- **医护、洁物与污物路径**在 Mock 成果中分别记录。医护从独立入口经后勤内廊到诊区前室，洁物从补给口经接收间抵达治疗洁物间，污物从治疗污物间经后勤内廊到暂存间后外运。三条路径部分共用后勤内廊，时段分隔和转运条件待核对{{cite:chd-clinic}}。
- **候诊与诊疗环境**可参考诊所循证设计专著和医疗环境研究{{cite:devlin-book,ulrich-2008}}，把视听隐私、日光、视景与噪声列为后续方案比选指标。临床服务条件明确后，再核对需独立候诊的专科和可共用的设施。

### 5. 模拟复核与设计策略

拓扑图展示清单中的全部实例，区分直接通行、邻接、邻近、经由和分隔。依据入口组织条文{{cite:gb51039-outpatient}}，预检分诊设在门厅并与主入口邻接，公共候诊和污物暂存须避免直连。实际净宽、疏散距离、无障碍和设备搬运仍须凭场地与图纸查验。

**下一步**　结合实际平面比较主廊式与分组候诊式布局，并核对取药回流、共享设施到达距离及后勤交叉点。`
}
