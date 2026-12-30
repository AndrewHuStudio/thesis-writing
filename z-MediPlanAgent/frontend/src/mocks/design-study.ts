import { outpatientGrossArea, outpatientProgram } from './outpatient-program.ts'
import { zoneGroups, zoneVisual } from '../features/artifacts/topology/topology-taxonomy.ts'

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

export function sampleTables() {
  const programmedArea = program.reduce((total, space) => total + space.area, 0)
  const spaceCount = program.reduce((total, space) => total + space.count, 0)
  const areaRows = program.map(({ name, count, area, rooms: examples }) =>
    `| ${name} | ${count} | ${areaText(area)} | ${examples}等 |`).join('\n')
  return `## 约 ${areaText(outpatientGrossArea)} m² 综合门诊首层任务书

仅供组件测试的示例清单。

| 资料 | 示例 |
| --- | --- |
| 门诊案例 | Parkland、UConn{{cite:parkland,uconn}} |

| 功能分区 | 空间数 | 策划面积（m²） | 典型空间 |
| --- | ---: | ---: | --- |
${areaRows}
| **已列空间合计** | **${spaceCount}** | **${areaText(programmedArea)}** | 与图谱实例一致 |`
}
