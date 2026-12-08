import type { AnswerSource } from '../features/answer/answer-types'

export const standard: AnswerSource = {
  id: 'gb51039-outpatient', kind: 'standard', title: '综合医院建筑设计标准',
  location: 'GB 51039-2014（2024 年版） · 5.2.2A · PDF 第 25 页',
  summary: '门诊空间按公共、诊疗、医辅工作和交通区域组织。预检分诊设施应靠近门诊入口，以便引导、分流和转运。',
}
export const strada: AnswerSource = {
  id: 'strada', kind: 'case', title: 'Strada 门诊中心',
  location: 'Williams Blackstock Architects · 项目说明',
  url: 'https://www.wba-architects.com/strada',
  summary: '项目说明记录了多个门诊单元共用中央门厅、接待和候诊空间，并由集中设置的检验与放射部门提供支持。',
}
export const parkland: AnswerSource = {
  id: 'parkland', kind: 'case', title: 'Parkland Moody 门诊中心',
  location: '美国建筑师学会 · 项目亮点',
  url: 'https://www.aia.org/design-excellence/award-winners/parkland-moody-outpatient-center',
  summary: '美国建筑师学会的项目介绍记录了多个门诊集中布置，并以统一的诊区模块支持专科调整及相邻诊区之间的组织。',
}
export const uconn: AnswerSource = {
  id: 'uconn', kind: 'case', title: '康涅狄格大学门诊中心',
  location: 'Perkins Eastman · 项目说明',
  url: 'https://www.perkinseastman.com/projects/university-of-connecticut-health-center-outpatient-pavilion/',
  summary: '设计方介绍了模块化诊疗空间，以适应未来诊区调整。',
}
export const paper: AnswerSource = {
  id: 'ulrich-2008', kind: 'paper', title: '循证医疗建筑设计研究综述',
  location: 'Ulrich 等 · HERD 1(3), 61–125 · 2008',
  url: 'https://pubmed.ncbi.nlm.nih.gov/21161908/',
  summary: '该综述将声环境、自然景观和日光列入医疗环境的设计证据，适合用于提出候诊空间舒适性核对项。',
}

const vaClinic: AnswerSource = {
  id: 'va-kernersville', kind: 'case', title: 'VA Kernersville 门诊中心',
  location: 'Perkins Eastman · 项目说明',
  url: 'https://www.perkinseastman.com/projects/va-kernersville-health-care-center/',
  summary: '入口门厅与组织各患者候诊区的主通道相交。设计方还介绍了通过高窗和楼板开口将日光引入低层的做法。',
}
const nhs: AnswerSource = {
  id: 'nhs-hbn12', kind: 'guidance', title: '英国 NHS 门诊部设计指引',
  location: 'Health Building Note 12 · 2004',
  url: 'https://www.england.nhs.uk/publication/designing-an-out-patients-department-hbn-12/',
  summary: '指引讨论急性医院及治疗中心门诊部的规划设计，可用于对照服务范围、就诊环节和配套空间。',
}
const book: AnswerSource = {
  id: 'devlin-book', kind: 'book', title: 'Transforming the Doctor’s Office',
  location: 'Ann Sloan Devlin · Routledge',
  url: 'https://www.routledge.com/Transforming-the-Doctors-Office-Principles-from-Evidence-based-Design/Devlin/p/book/9781315796260',
  summary: '出版方介绍该书以循证设计讨论诊所选址、布局、家具和候诊体验。',
}
const wayfinding: AnswerSource = {
  id: 'devlin-wayfinding', kind: 'paper', title: '医疗设施中的寻路研究',
  location: 'Devlin · Behavioral Sciences 4(4), 423–436 · 2014',
  url: 'https://doi.org/10.3390/bs4040423',
  summary: '综述讨论平面构型、可见线索以及使用者特征对医疗设施寻路的影响。',
}
const clinicChecklist: AnswerSource = {
  id: 'chd-clinic', kind: 'guidance', title: '门诊中心循证设计核对表',
  location: 'The Center for Health Design · 2015',
  url: 'https://healthdesign.org/insights-solutions/ambulatory-care-center-design-tool',
  summary: '核对表按患者、医护与共享空间组织设计检查，涵盖隐私、寻路、流线和灵活性等目标。',
}

export const designStudySources = [standard, strada, parkland, uconn, vaClinic, nhs, book, paper, wayfinding, clinicChecklist]
