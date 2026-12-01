import React, { useState } from 'react';
import {
  AimOutlined, ApartmentOutlined, AuditOutlined, BlockOutlined, BranchesOutlined,
  CheckOutlined, ClockCircleOutlined, CloseOutlined, ClusterOutlined,
  EyeOutlined, FileSearchOutlined, ForkOutlined, FormOutlined, GatewayOutlined, LayoutFilled,
  LoadingOutlined, PauseOutlined, ProfileFilled, ReloadOutlined,
  RightOutlined, SettingOutlined, TeamOutlined, ToolOutlined, WarningOutlined,
} from '@ant-design/icons';

const roles = {
  task: ['需求分析智能体', 'avatar-task.png'],
  gcn: ['平面拓扑智能体', 'avatar-gcn.png'],
  generation: ['平面生成智能体', 'avatar-generation.png'],
  evaluation: ['方案审查智能体', 'avatar-evaluation.png'],
};
const tools = {
  read_brief: ['读取任务书', FileSearchOutlined],
  interpret_brief: ['解读空间需求', FileSearchOutlined],
  interpret_journeys: ['解读使用流线', BranchesOutlined],
  resume: ['打开需求草稿', FileSearchOutlined], analyze: ['读取首层配置', FileSearchOutlined],
  confirm_site: ['核对红线与进场点', AimOutlined], edit_site: ['更新场地几何', FormOutlined],
  clear_redline: ['撤下当前红线', FormOutlined], suggest_redline: ['推算暂定红线', BlockOutlined],
  revise_space: ['重算空间面积', FormOutlined], recommend_cases: ['查找参考案例', FileSearchOutlined],
  select_cases: ['记录案例选择', FormOutlined], retrieve_standards: ['从项目自建知识库检索规范原页', FileSearchOutlined],
  confirm_standards: ['记录条文核对结果', AuditOutlined], release: ['校验需求交接包', AuditOutlined],
  draft_program: ['拟定空间清单', FormOutlined],
  access_gcn: ['连通关系预测', ApartmentOutlined],
  boundary_layout_gcn: ['边界布局预测', BlockOutlined],
  apiyi_layout_advice: ['模型拓扑建议', ClusterOutlined],
  corridor_search: ['走廊搜索', BranchesOutlined],
  room_placement: ['房间落位', LayoutFilled],
  geometry_audit: ['几何质检', AuditOutlined],
  room_summary: ['房间统计', ProfileFilled],
  route_graph: ['路径分析', ForkOutlined],
  sight_line: ['入口视线分析', EyeOutlined],
  flow_overlap: ['流线重叠分析', GatewayOutlined],
  patient_simulation: ['客流情景模拟', TeamOutlined],
  读取项目空间清单: ['读取项目空间清单', FileSearchOutlined],
  解析清单请求: ['解析清单请求', FormOutlined],
};
const states = {
  running: ['执行中', LoadingOutlined, 'active'],
  completed: ['已完成', CheckOutlined, 'success'],
  awaiting_confirmation: ['等待确认', ClockCircleOutlined, 'attention'],
  retrying: ['重新生成', ReloadOutlined, 'attention'],
  degraded: ['已降级', WarningOutlined, 'attention'],
  failed: ['质检未通过', CloseOutlined, 'error'],
  error: ['运行失败', CloseOutlined, 'error'],
  abort: ['已取消', PauseOutlined, 'stopped'],
};
const space = id => ({'@entry': '入口', '@corridor': '走廊'}[id] || id);
const pairText = pair => pair.map(space).join(' ↔ ');

function resultRows(event) {
  const rows = [];
  if (event.rooms) rows.push(['空间清单', event.rooms.map(r => r.id + ' ' + r.name).join('、')]);
  for (const [field, label] of [['required', '必须直连'], ['forbidden', '禁止直连'], ['doors', '实际门洞']]) {
    if (event[field]) rows.push([label, event[field].map(pairText).join('、') || '无']);
  }
  if (event.candidates) rows.push(['候选连接评分', event.candidates.map(c =>
    pairText(c.pair) + '（' + c.score.toFixed(3) + '）').join('、') || '无候选']);
  for (const check of event.connection_checks || []) {
    rows.push(['直连核查', [pairText(check.pair), check.requirement === 'required_connections' ? '必须直连' : '禁止直连',
      check.door_present ? '有门洞' : '无门洞', check.passed ? '满足' : '未满足'].join(' · ')]);
  }
  for (const [key, label] of [['patient_route', '患者路线'], ['staff_route', '医护路线']]) {
    const route = event.routes?.[key];
    if (route) rows.push([label, route.endpoints ? route.endpoints.map(space).join(' → ') + ' · ' +
      (route.status === 'reachable' && Number.isFinite(route.length_m) ? route.length_m.toFixed(1) + '\u00a0m' : '不可达') : '未指定起终点']);
  }
  if (event.unreachable) rows.push(['从入口无法到达', event.unreachable.map(space).join('、') || '无']);
  return rows;
}

function summary(events, status) {
  const last = events.at(-1);
  if (last.reason || last.issues?.length) return status;
  if (last.activity) return last.activity;
  if (last.status === 'running' && last.tools?.length)
    return last.tools.map(id => tools[id]?.[0] || id).join('、');
  const facts = Object.assign({}, ...events);
  if (facts.scheme_count && last.stage === 'evaluation') return '已审查 ' + facts.scheme_count + ' 个方案';
  if (facts.scheme_count && last.stage === 'generation') return '已生成 ' + facts.scheme_count + ' 个方案';
  const values = [];
  if (facts.room_count != null) values.push(facts.room_count + ' 间房');
  if (facts.unreachable_count != null) values.push(facts.unreachable_count === 0 ? '均可从入口到达' : facts.unreachable_count + ' 间从入口无法到达');
  if (facts.score_count != null) values.push(facts.score_count + ' 个连通评分');
  if (facts.doors) values.push(facts.doors.length + ' 组门洞连接');
  if (last.status === 'awaiting_confirmation') values.push(status);
  return values.join(' · ') || status;
}

function RunInputs({ inputs, editable }) {
  return <div className="output">
    <dl aria-label="本次生成输入">
      {inputs.case_name ? <div><dt>清单来源</dt><dd>{inputs.case_name}</dd></div>
        : inputs.example && <div><dt>示例来源</dt><dd>内置建筑边界与房间清单</dd></div>}
      {inputs.case_note && <div><dt>面积依据</dt><dd>{inputs.case_note}</dd></div>}
      <div><dt>建筑边界</dt><dd>{inputs.boundary}</dd></div>
      <div><dt>预览采用的入口</dt><dd>{inputs.entrance}</dd></div>
      <div><dt>空间清单</dt><dd>{inputs.rooms}</dd></div>
    </dl>
    {editable && <button className="edit-inputs" onClick={() => window.chrome.webview.postMessage({editInputs: true})}>查看边界简图</button>}
  </div>;
}

function Stage({ stage, events, active, inputs, editable }) {
  const [manualOpen, setManualOpen] = useState(null);
  const usesCurrentProgram = stage === 'task' && inputs && !events.some(e => e.tools?.length);
  const [label, avatar] = usesCurrentProgram ? ['沿用空间清单', null] : roles[stage] || [stage, null];
  const last = events.at(-1);
  const [status, Badge, tone] = states[last.status] || [last.status || '状态未知', AimOutlined, 'stopped'];
  const expanded = manualOpen ?? (active || tone === 'error' || tone === 'attention');
  const rows = resultRows(Object.assign({}, ...events));
  const showPreviewNote = Boolean(inputs && stage === 'generation');
  const entries = [];
  let attempt;
  events.forEach((event, index) => {
    if (event.attempt != null && event.attempt !== attempt) {
      attempt = event.attempt;
      entries.push(<li className="attempt" key={'a' + index}>第 {attempt} 次布局</li>);
    }
    event.tools?.forEach((id, n) => {
      const [name, Icon] = tools[id] || [id, ToolOutlined];
      const running = active && event === last && event.status === 'running';
      entries.push(<li className="tool" data-tool={id} data-running={running} key={index + '-' + n}>
        <Icon aria-hidden="true"/><span className="tool-name" title={id}>{name}</span></li>);
    });
    if (event.activity) {
      entries.push(<li className="activity" key={'receipt' + index}>{event.activity}</li>);
    }
    const note = [event.reason, ...(event.issues || [])].filter(Boolean).join(' · ');
    if (note) entries.push(<li className="notice" key={'n' + index}>
      <WarningOutlined aria-hidden="true"/><span>{states[event.status]?.[0] || status} · {note}</span>
    </li>);
  });
  const showInputs = Boolean(inputs && stage === 'task');
  const hasDetails = Boolean(entries.length || rows.length || showInputs || showPreviewNote);
  const open = expanded && hasDetails;
  const heading = <>
    <span className="agent-mark" aria-hidden="true">
      {avatar ? <img className="agent-avatar" src={avatar} width={30} height={30} alt="" />
        : usesCurrentProgram ? <ProfileFilled/> : <SettingOutlined/>}
      <span className={'badge ' + tone}><Badge/></span>
    </span>
    <span className="agent-copy"><strong>{label}</strong><span className="stage-summary">{
      open && last.status === 'running' ? status : summary(events, status)
    }</span></span>
    {hasDetails && <RightOutlined className="chevron" aria-hidden="true"/>}
  </>;
  const accessibleName = label + '，' + status;
  return <li className="stage" data-stage={stage} data-status={last.status}>
    {hasDetails ? <button className="stage-row" aria-expanded={open} aria-label={accessibleName}
      aria-controls={'details-' + stage} onClick={() => setManualOpen(!open)}>{heading}</button>
      : <div className="stage-row" role="group" aria-label={accessibleName}>{heading}</div>}
    {hasDetails && <div id={'details-' + stage} className="stage-detail" hidden={!open}>
      {showInputs && <RunInputs inputs={inputs} editable={editable}/>}
      {showPreviewNote && <p className="run-note">质检通过后在 Rhino 中预览，选定方案后可写入文档。</p>}
      {entries.length > 0 && <ul className="tools" aria-label="阶段工具与执行记录">{entries}</ul>}
      {rows.length > 0 && <div className="output">
        {last.scheme_count > 1 && <strong className="scope">首个方案</strong>}
        <dl aria-label="阶段结果">{rows.map(([name, value], index) =>
          <div key={index}><dt>{name}</dt><dd>{value}</dd></div>)}</dl></div>}
    </div>}
  </li>;
}

export function RunTree({ model }) {
  const grouped = new Map();
  for (const event of model.events) {
    if (!grouped.has(event.stage)) grouped.set(event.stage, []);
    grouped.get(event.stage).push(event);
  }
  const last = model.events.at(-1);
  return <main>
    {model.inputs && !grouped.has('task') && <RunInputs inputs={model.inputs} editable={model.canEditInputs}/>}
    {grouped.size > 0 && <ol className="run-tree" aria-label="智能体执行记录">{Array.from(grouped, ([stage, events]) =>
      <Stage key={stage} stage={stage} events={events} inputs={model.inputs} editable={model.canEditInputs}
        active={model.running && stage === last.stage}/>)}</ol>}
    {model.detail && (!last || model.detail !== last.reason) && <p className="run-note">{model.detail}</p>}
  </main>;
}
