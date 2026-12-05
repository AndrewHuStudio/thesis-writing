const modes = {patient:'患者', staff:'医护', stretcher:'推床', clean_supply:'洁物', used_supply:'回收物资'};
const kinds = {access:'可通行', staff_door:'医护工作门', near:'邻近', adjacent:'相邻', transfer_window:'交接窗',
  service_frontage:'服务面', separate:'分隔要求', forbid_direct:'禁止直连', via_corridor:'经走廊到达', direct:'直接连通'};
export const zones = {
  '公共服务区':'#518a80', '门诊诊察区':'#5c7eae', '检查检验区':'#8c72a9',
  '治疗处置区':'#b3705a', '药事服务区':'#7b8a55', '医辅后勤区':'#a58b51',
  '公共交通区':'#5c6b7b', '归属待核对':'#85818c'
};
const legacyRoles = {triage:'公共服务区',waiting:'公共服务区',reception:'公共服务区',consultation:'门诊诊察区',
  collection:'检查检验区',laboratory:'检查检验区',treatment:'治疗处置区',pharmacy:'药事服务区',
  staff_support:'医辅后勤区',supply:'医辅后勤区',used_supply:'医辅后勤区'};
const entries = new Set(['entry','site_entry']);
const circulation = new Set(['corridor','public_corridor','staff_corridor','stretcher_corridor','elevator','stairs','service_corridor']);
const natural = new Intl.Collator('zh-CN',{numeric:true});
const pairKey = pair => JSON.stringify([...pair].sort());

function relationGroup(e) {
  if (['separate','forbid_direct'].includes(e.kind)) return '分隔与禁直连';
  if (e.kind==='transfer_window') return '交接窗';
  if (e.kind==='staff_door' || (e.kind==='access' && e.modes.length===1 && e.modes[0]==='staff')) return '医护专用通行';
  if (['direct','via_corridor','access'].includes(e.kind)) return '通行';
  if (['near','adjacent'].includes(e.kind)) return '相邻与邻近';
  return kinds[e.kind] || e.kind;
}
function relationName(e) {
  if (e.kind === 'access' && e.modes.length === 1) return (modes[e.modes[0]] || e.modes[0])+'通行';
  return kinds[e.kind] || e.kind || '空间关系';
}
const lineStyles = {
  '分隔与禁直连':{stroke:'#ad695d',dash:'5 5'}, '医护专用通行':{stroke:'#7b9a93',dash:'7 4'},
  '相邻与邻近':{stroke:'#9389a0',dash:'2 5'}, '交接窗':{stroke:'#a38a62',dash:'8 3 2 3'}
};

export function graphModel(graph) {
  if (!graph.checksum || !Number.isInteger(graph.revision) || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges))
    throw Error('版本、校验码、节点或关系字段缺失');
  const nodes=new Map(), groups=new Map();
  for (const n of graph.nodes) {
    if (typeof n.id!=='string' || !n.id || nodes.has(n.id)) throw Error('空间 ID 缺失或重复');
    const role=graph.room_functions?.[n.id] || graph.room_functions?.[n.space_id];
    const zone=Object.hasOwn(zones,n.functional_zone) ? n.functional_zone :
      ['service_corridor','staff_corridor'].includes(n.kind) ? '医辅后勤区' : entries.has(n.kind) || circulation.has(n.kind) ? '公共交通区' :
      legacyRoles[role] || legacyRoles[n.type] || (Object.hasOwn(zones,n.type)?n.type:'归属待核对');
    const kind=n.kind || n.type;
    const level=circulation.has(kind) ? 'circulation' : entries.has(kind) ? 'entry' : 'room';
    const room={ id:n.id, zone, label:n.name || n.id, level,
      area:Number.isFinite(n.target_net_m2) && n.target_net_m2 > 0 ? n.target_net_m2 : null,
      width:Number.isFinite(n.width_m) && n.width_m > 0 ? n.width_m : null };
    nodes.set(room.id,room);
    if (!groups.has(zone)) groups.set(zone,[]);
    groups.get(zone).push(room);
  }
  for(const rooms of groups.values()) rooms.sort((a,b)=>natural.compare(a.id,b.id));
  const records=[...graph.edges];
  for(const rule of graph.constraints || []) {
    if(['separate','forbid_direct'].includes(rule.relation) && rule.pair?.length===2 && rule.pair.every(id=>nodes.has(id)) &&
      !records.some(e=>e.kind===rule.relation && Array.isArray(e.pair) && pairKey(e.pair)===pairKey(rule.pair)))
      records.push({...rule,kind:rule.relation});
  }
  const parallel=new Map(), adjacent=new Map([...nodes.keys()].map(id=>[id,new Set()]));
  const edges=records.map((e,index)=>{
    if(!Array.isArray(e.pair) || e.pair.length!==2 || e.pair.some(id=>!nodes.has(id))) throw Error('关系含未知端点');
    const relation={...e,index,modes:e.modes || []};
    const [source,target]=[...e.pair].sort();
    const group=relationGroup(relation);
    const edge={index,source,target,group,name:relationName(relation),style:lineStyles[group]};
    const key=pairKey(e.pair);
    if (!parallel.has(key)) parallel.set(key,[]);
    parallel.get(key).push(edge);
    adjacent.get(source).add(target);
    adjacent.get(target).add(source);
    return edge;
  });
  for(const related of parallel.values()) {
    const curveSide = related[0].index % 2 ? -1 : 1;
    related.forEach((edge,i)=>{ edge.bend=(i-(related.length-1)/2)*14; edge.curveSide=curveSide; });
  }
  const overviewLabels = new Set();
  for (const rooms of groups.values()) {
    rooms.filter(room => room.level === 'room' && adjacent.get(room.id).size)
      .sort((a,b) => adjacent.get(b.id).size - adjacent.get(a.id).size)
      .slice(0, 2).forEach(room => overviewLabels.add(room.id));
  }
  return {checksum:graph.checksum,nodes,groups,edges,adjacent,overviewLabels,pending:graph.pending_count || 0};
}
