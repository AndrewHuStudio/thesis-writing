import type { AnswerSource, AnswerSuggestion } from '../features/answer/answer-types'
import type { Message, RunEvent } from '../features/chat/runEvents'

const standard: AnswerSource = {
  id: 'gb51039-outpatient', kind: 'standard', title: '综合医院建筑设计标准',
  location: 'GB 51039-2014（2024 年版） · 5.2.2A · PDF 第 25 页',
  summary: '门诊空间按公共、诊疗、医辅工作和交通区域组织。预检分诊设施应靠近门诊入口，以便引导、分流和转运。',
}
const strada: AnswerSource = {
  id: 'strada', kind: 'case', title: 'Strada 门诊中心',
  location: 'Williams Blackstock Architects · 项目说明',
  url: 'https://www.wba-architects.com/strada',
  summary: '项目说明记录了多个门诊单元共用中央门厅、接待和候诊空间，并由集中设置的检验与放射部门提供支持。',
}
const parkland: AnswerSource = {
  id: 'parkland', kind: 'case', title: 'Parkland Moody 门诊中心',
  location: '美国建筑师学会 · 项目亮点',
  url: 'https://www.aia.org/design-excellence/award-winners/parkland-moody-outpatient-center',
  summary: '美国建筑师学会的项目介绍记录了多个门诊集中布置，并以统一的诊区模块支持专科调整及相邻诊区之间的组织。',
}
const uconn: AnswerSource = {
  id: 'uconn', kind: 'case', title: '康涅狄格大学门诊中心',
  location: 'Perkins Eastman · 项目说明',
  url: 'https://www.perkinseastman.com/projects/university-of-connecticut-health-center-outpatient-pavilion/',
  summary: '设计方介绍了模块化诊疗空间，以适应未来诊区调整。',
}
const paper: AnswerSource = {
  id: 'ulrich-2008', kind: 'paper', title: '循证医疗建筑设计研究综述',
  location: 'Ulrich 等 · HERD 1(3), 61–125 · 2008',
  url: 'https://pubmed.ncbi.nlm.nih.gov/21161908/',
  summary: '该综述将声环境、自然景观和日光列入医疗环境的设计证据，适合用于提出候诊空间舒适性核对项。',
}

type Scenario = {
  intro: string
  body: string
  sources: AnswerSource[]
  suggestions: AnswerSuggestion[]
}

const briefSuggestion: AnswerSuggestion = {
  id: 'brief-followup', label: '基于上述分析编制门诊设计任务书',
  prompt: '请基于上述分析编制门诊设计任务书，列出功能分区、房间数量、净面积及待确认条件。',
}

const caseResearch: Scenario = {
  intro: '我会对照已公开的门诊案例与规范条文，整理空间配置和组织建议。',
  sources: [strada, standard, parkland, uconn, paper],
  body: `## 门诊空间配置与案例比较

### 1. 功能空间配置

入口附近安排预检分诊和导引，再按公共、诊疗、医辅和交通四类空间组织配置。把中央门厅、接待与候诊的共用方式作为比较方案。{{cite:gb51039-outpatient,strada}}

### 2. 诊区组织

Strada 的共用接待与候诊、Parkland 和康涅狄格大学项目的模块化诊区，可以作为策划阶段的对照。建议先画出标准诊区，再梳理哪些检查、候诊和服务设施适合共用。{{cite:strada,parkland,uconn}}

### 3. 候诊环境

把采光、视景和声环境列为候诊设计的核对项，并结合高峰到诊量估算候诊需求。{{cite:ulrich-2008}}

下一步可用建设规模、科室清单和入口条件推敲功能配置。`,
  suggestions: [
    briefSuggestion,
    { id: 'compare-clinics', label: '进一步比较门诊功能分区', prompt: '请比较这些门诊案例的候诊组织、共享设施和诊区模块，并说明各策略的适用条件。' },
  ],
}

const standardReview: Scenario = {
  intro: '我会先核对门诊部用房条文的版本与定位，再整理可用于方案复核的要求。',
  sources: [standard],
  body: `## 门诊用房规范分析

### 分区与入口

将公共、诊疗、医辅工作和交通区域纳入初步配置。预检分诊设施靠近门诊入口，需结合入口导引、就诊分流及特殊患者转运共同复核。{{cite:gb51039-outpatient}}

### 方案核对项

- 入口图上标出预检分诊与公共服务的位置。
- 用功能清单逐项对应公共、诊疗、医辅和交通空间。
- 以项目实际科室和运营方式补充专科辅助用房。

条文对应的公开文本可从[门诊部用房章节](https://gf.cabr-fire.com/article-69925.htm)复核。`,
  suggestions: [
    { id: 'checklist', label: '整理门诊用房核对清单', prompt: '请根据上面的规范分析整理门诊用房核对清单，区分条文要求、项目条件和需补证的事项。' },
  ],
}

function designBrief(attachments: string[]): Scenario {
  const files = attachments.filter(name => !name.endsWith('（模拟）'))
  const uploads: AnswerSource[] = files.map((name, index) => ({
    id: `attachment-${index + 1}`, kind: 'upload', title: name, location: '本轮附件 · 文件名',
    summary: '已列入本轮资料清单。模拟回复仅使用文件名，未读取附件内容。',
  }))
  return {
    intro: '我会整理门诊功能配置、面积暂估和需要确认的条件。',
    sources: [standard, ...uploads],
    body: `## 门诊设计任务书草案

预检分诊安排在门诊入口附近。诊疗、医辅和交通区域需在详细配置中分别落实。{{cite:gb51039-outpatient}}

### 示例房间与净面积

下表为模拟测算，数量和面积可随项目条件调整。面积单位为 m²。

| 功能分区 | 房间或空间 | 数量 | 单间净面积 | 合计净面积 |
| --- | --- | ---: | ---: | ---: |
| 公共服务 | 入口预检分诊 | 1 | 18 | 18 |
| 公共服务 | 候诊区 | 1 | 48 | 48 |
| 诊疗 | 普通诊室 | 4 | 16 | 64 |
| 诊疗 | 治疗室 | 1 | 24 | 24 |
| 医辅 | 污洗间 | 1 | 8 | 8 |
| **合计** | | | | **162** |

### 待确认条件

- 确认门诊峰值、科室组成、并行诊室数量和出入口位置。
- 复核候诊方式与面积，并另行核算公共交通和设备占用。
${uploads.length ? `\n已将上传资料列入核对清单。模拟草案尚未使用附件正文。{{cite:${uploads.map(source => source.id).join(',')}}}\n` : ''}
任务书工作编号可暂记为 \`OPD-01\`。`,
    suggestions: [
      { id: 'space-review', label: '复核房间面积与候诊配置', prompt: '请根据高峰到诊量和科室配置复核草案的房间数量、候诊面积与需补充的交通空间。' },
    ],
  }
}

type MockStep = { delay: number; event: RunEvent }

function stream(value: string) {
  return value.match(/[^]{1,7}/gu) ?? []
}

export function mockAnswer(message: Message): MockStep[] | undefined {
  const text = message.text.trim()
  const steps: MockStep[] = []
  const emit = (event: RunEvent, delay = 105) => steps.push({ event, delay })

  if (/^(你好|您好|你能做什么)[！!？?。\s]*$/u.test(text)) {
    for (const delta of stream('你好，我可以协助整理门诊设计需求、比对案例与条文，也可以帮助编制和复核设计任务书。')) {
      emit({ type: 'text', id: 'greeting', delta }, 30)
    }
    emit({ type: 'status', status: 'done' }, 200)
    return steps
  }

  const scenario = /(?:编制|起草|拟定).{0,16}任务书|任务书.{0,8}(?:编制|草案)/u.test(text) ? designBrief(message.attachments) :
    /规范分析|规范核[对查]|核对.{0,12}(?:规范|条文)|分析.{0,12}(?:规范|条文)/u.test(text) ? standardReview :
    /案例研究|(?:研究|比较|对比).{0,16}(?:门诊|案例)|门诊.{0,12}案例/u.test(text) ? caseResearch : undefined
  if (!scenario) return

  const replyId = 'professional'
  for (const delta of stream(scenario.intro)) emit({ type: 'text', id: 'intro', delta }, 35)
  emit({ type: 'answer-sources', replyId, sources: scenario.sources })
  for (const delta of stream(scenario.body)) emit({ type: 'answer-delta', replyId, delta }, 29)
  emit({ type: 'answer-suggestions', replyId, suggestions: scenario.suggestions }, 190)
  emit({ type: 'status', status: 'done' }, 220)
  return steps
}
