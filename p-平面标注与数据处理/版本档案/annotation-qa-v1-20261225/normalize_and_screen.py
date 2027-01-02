"""Width-normalize and classify optional training selection, preserving all observed nodes/relations."""
import argparse,collections,csv,hashlib,json,math,pathlib,re
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def comps(ids,edges):
 adj={k:set() for k in ids}
 for a,b in edges:adj[a].add(b);adj[b].add(a)
 seen=set();out=[]
 for n in sorted(ids):
  if n in seen:continue
  todo=[n];seen.add(n);cs=[]
  while todo:
   k=todo.pop();cs.append(k)
   for j in adj[k]-seen:seen.add(j);todo.append(j)
  out.append(tuple(sorted(cs)))
 return set(out)
# Only explicit non-personnel shafts/voids with no associated observed access or entrance, never based on area.
SHAFT=re.compile(r'^(?:[东西南北中]侧)?(?:管井|设备竖井|设备井|电井|新风井|排风井|强电井|弱电井|水管井|风井|水暖井|空调管井|电气竖井|管道井|烟井|电缆井|综合管井|竖井)(?:[（(][^）)]*[）)]|[0-9一二三四五六七八九]*)?$')
NONROOM=re.compile(r'^(?:墙体|墙间夹缝|结构柱|装饰夹层|墙垛|装饰空隙)(?:[（(][^）)]*[）)]|[0-9一二三四五六七八九]*)?$')
def choose(n,degree,raw_connections):
 b=n['baseline_semantics'];v=n['suggested'];name=b['raw']['name'] or '';t=b['type'];z=b['functional_zone'];background=v['zone']=='not_applicable'
 explicit=(t=='building_services' and bool(SHAFT.fullmatch(name.strip()))) or bool(NONROOM.fullmatch(name.strip()))
 connected=bool(degree or raw_connections)
 if background:
  status='uncertain' if connected else 'exclude'
  reason='background_has_recorded_access_retained_pending_study_scope' if connected else 'background_not_personnel_room_no_recorded_access'
 elif explicit:
  status='uncertain' if connected else 'exclude'
  reason='explicit_nonpersonnel_shaft_has_recorded_access_preserve' if connected else 'explicit_nonpersonnel_shaft_no_recorded_access'
 elif t=='unknown' or z=='unknown' or b['known']=='unknown':
  status='uncertain';reason='original_semantics_unresolved_provisional_suggestion_not_truth'
 else:
  status='include';reason='recognized_research_space_including_necessary_support_and_circulation'
 return dict(status=status,reason=reason,source_name=name,source_type=t,source_zone=z,reviewed_access_degree=degree,raw_access_or_entrance_count=raw_connections,area_threshold_used=False,retain_node_in_safe_graph=status!='exclude',generated_room_candidate=not background,confidence='source_evidence_based_safe_screen' if status!='uncertain' else 'uncertain_retained',do_not_modify_source=True)
def normalize(n,origin,W):
 g=n['geometry'];x,y=origin
 def pt(p):return [(p[0]-x)/W,(p[1]-y)/W]
 po=[pt(p) for p in g['polygon_px']];cx=pt(g['centroid_px']);ip=pt(g['interior_point_px'])
 a,b,A,B=g['bbox_px'];vv=dict(coordinate_unit='one annotated coverage width W',polygon_width_normalized=po,centroid_width_normalized=cx,interior_point_width_normalized=ip,bbox_width_normalized=[(a-x)/W,(b-y)/W,(A-x)/W,(B-y)/W],oriented_long_width_normalized=g['oriented_long_px']/W,oriented_short_width_normalized=g['oriented_short_px']/W,bbox_width_width_normalized=g['bbox_width_px']/W,bbox_height_width_normalized=g['bbox_height_px']/W,polygon_area_width2_normalized=g['polygon_area_px2']/(W*W),area_share_of_sum=g['polygon_area_share_of_sum'],metric_dimensions=None)
 assert all(max(abs(p[0]*W+x-o[0]),abs(p[1]*W+y-o[1]))<1e-7*max(W,1) for p,o in zip(po,g['polygon_px']))
 assert abs(vv['oriented_long_width_normalized']/vv['oriented_short_width_normalized']-g['oriented_aspect_ratio'])<1e-8
 return vv
def main():
 a=argparse.ArgumentParser();a.add_argument('--integrated',required=True,type=pathlib.Path);args=a.parse_args();out=args.integrated.resolve();mp=out/'manifest.json';m=read(mp);all_counts=collections.Counter();by_type=collections.defaultdict(collections.Counter);by_reason=collections.Counter();total_edges=total_raw=0;reviews=[]
 for s in m['samples']:
  t=out/s['sample_id'];f=t/'integrated.json';v=read(f)
  # This is the independent derived version only; no source mutation.
  assert sha(f)==s['files']['integrated.json']
  x,y,X,Y=v['floor']['annotation_bounds_px'];W=X-x;assert W>0
  v['floor']['coordinate_system']['width_normalized']=dict(origin_px=[x,y],axis_x='right',axis_y='down',reference_length_px=W,reference='annotated coverage width; not surveyed building width',formula_x='(x-xmin)/W',formula_y='(y-ymin)/W',formula_length='Lpx/W',formula_area='Apx2/W²',aspect_ratio_preserved=True,coverage_height_normalized=(Y-y)/W)
  raw=v['relations']['raw_typed'];edges=[tuple(e) for e in v['relations']['reviewed_direct_access']['access']];degree=collections.Counter(k for e in edges for k in e);rawdeg=collections.Counter(k for q in raw if q['type'] in {'access','entrance'} for k in [q.get('source'),q.get('target')] if k is not None);ids={n['space_id'] for n in v['rooms']};drop=set();counts=collections.Counter()
  for n in v['rooms']:
   k=n['space_id'];g=normalize(n,(x,y),W);n['width_normalized_geometry']=g
   filt=choose(n,degree[k],rawdeg[k]);n['training_screen']=filt;counts[filt['status']]+=1;by_type[filt['source_type']][filt['status']]+=1;by_reason[filt['reason']]+=1
   if filt['status']=='exclude':drop.add(k)
  safe_ids=ids-drop;safe_edges=[e for e in edges if set(e)<=safe_ids];before=comps(ids,edges);after=comps(safe_ids,safe_edges)
  assert safe_edges==edges and before-after=={(k,) for k in drop} and not (after-before)
  assert all(not rawdeg[k] for k in drop)
  v['training_screen_summary']=dict(status_counts=dict(counts),safe_graph_nodes=len(safe_ids),excluded_ids=sorted(drop),uncertain_retained=True,reviewed_edges_before=len(edges),reviewed_edges_after=len(safe_edges),non_isolated_components_unchanged=True,components_before=len(before),components_after=len(after),bridge_nodes_removed=0,prediction_labels_not_changed=True)
  v['relations']['training_screen_safe_graph']=dict(retained_space_ids=sorted(safe_ids),reviewed_access_pairs=[list(e) for e in safe_edges],no_new_edges=True,status='screen_only_not_retrained')
  write(f,v)
  # Rebuild the independent room table with normalized data and selection flag.
  with (t/'rooms.tsv').open('w',encoding='utf-8-sig',newline='') as ff:
   w=csv.writer(ff,delimiter='\t');w.writerow(['space_id','原图名称','建议名称','原用途','建议用途','原分区','建议分区','板块','候选组团','置信','重心X_px','重心Y_px','长_px','宽_px','面积_px2','面积份额','归一中心X/W','归一中心Y/W','归一长/W','归一宽/W','归一面积/W²','米制','训练筛选','筛选依据'])
   for n in v['rooms']:
    b=n['baseline_semantics'];g=n['geometry'];u=n['width_normalized_geometry'];r=n['suggested'];filt=n['training_screen'];w.writerow([n['space_id'],b['raw']['name'],r['name'],b['type'],r['type'],b['functional_zone'],r['zone'],r['board_label'],n['candidate_group_id'],r['confidence'],*g['centroid_px'],g['oriented_long_px'],g['oriented_short_px'],g['polygon_area_px2'],g['polygon_area_share_of_sum'],*u['centroid_width_normalized'],u['oriented_long_width_normalized'],u['oriented_short_width_normalized'],u['polygon_area_width2_normalized'],'未知',filt['status'],filt['reason']])
  s['files']['integrated.json']=sha(f);s['files']['rooms.tsv']=sha(t/'rooms.tsv');s['training_screen']=v['training_screen_summary'];all_counts.update(counts);total_edges+=len(edges);total_raw+=len(raw)
  reviews.append(dict(sample_id=s['sample_id'],**v['training_screen_summary']))
 m['width_normalization']='all x/y/lengths use one common coverage width W, area / W², no metric conversion';m['training_screen']=dict(status_counts=dict(all_counts),by_type={k:dict(v) for k,v in by_type.items()},by_reason=dict(by_reason),removed_direct_access_edges=0,bridge_nodes_removed=0,reviewed_edges_preserved=total_edges,raw_relations_preserved=total_raw,uncertain_retained=True,sample_summaries=reviews)
 write(mp,m);print(json.dumps(m['training_screen'].copy()|{'sample_summaries':None},ensure_ascii=False))
if __name__=='__main__':main()

