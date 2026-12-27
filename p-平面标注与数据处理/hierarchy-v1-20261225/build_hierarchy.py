"""Frozen hierarchical dataset; historical observations and design inventory proxy isolated."""
import argparse,collections,hashlib,json,pathlib,sys,math,xml.etree.ElementTree as E
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def rows(p):return list(map(json.loads,p.read_text(encoding='utf-8').splitlines()))
FIELDS=['type','level','known','scope','functional_zone']
ABSENT={'unknown','not_applicable'}
def observed_regions(path,sid,index,decisions):
 result=[]
 for _,e in E.iterparse(path,('end',)):
  at=e.attrib
  if 'data-region-id' in at and 'data-member-spaces' in at:
   rid=at['data-region-id']; members=at['data-member-spaces'].split()
   assert len(set(members))==len(members) and set(members)<=index
   poly=[]
   for z in e:
    if z.tag.endswith('}polygon') and z.get('points'):
     poly.append([[float(q) for q in tok.split(',')] for tok in z.get('points').split()])
   revision=decisions.get('region_review',{}).get(sid,{}).get(rid)
   if revision:assert revision['label']==at['data-region-name']
   result.append(dict(region_id=f'obs:svg:{sid}:{rid}',source_region_id=rid,label=at['data-region-name'],member_space_ids=members,evidence='original_svg',region_review=revision,outline_px=poly or None,department_instance_id=None,status='observed_region_not_verified_department'))
  # preserve children until parent is read
 assert len({x['region_id'] for x in result})==len(result)
 return result
def historical_context(sid,raw,decisions):
 result=[];index={s['id'] for s in raw}
 for c in decisions.get('local_context',{}).get(sid,[]):
  members=sorted(s['id'] for s in raw if s.get('scope')==c['raw_scope']) if 'raw_scope' in c else list(c['members'])
  assert set(members)<=index
  result.append(dict(region_id=f'obs:context:{sid}:{c["id"]}',member_space_ids=members,evidence='semantic_decisions.local_context',decision=c,status='historical_semantic_context_not_verified_department',department_instance_id=None))
 return result
def design_nodes(inventory,decisions,names,extract):
 # Explicit allowlist only; original plan scope, geometry, region, access are excluded.
 result=[]
 for s in inventory:
  raw={'name':s['name'],'type':s['type'],'level':s['level'],'scope':'unclassified'}
  row=extract(raw,[],{},names,decisions)
  v={k:row[k] for k in FIELDS}
  # Only the original name/type rule is used; groups are category buckets not department instances.
  g=[v['scope'],v['functional_zone']] if v['scope'] not in ABSENT or v['functional_zone'] not in ABSENT else None
  result.append(dict(space_id=s['space_id'],name=s['name'],**v,department_instance_id=None,group_key=g,derivation_evidence=row['evidence']))
 return result
def design_edges(nodes,rules):
 s=[rules.Space(*(n[k] for k in FIELDS)) for n in nodes]
 e,c=rules.build_edges(s)
 return [dict(source=min(nodes[i]['space_id'],nodes[j]['space_id']),target=max(nodes[i]['space_id'],nodes[j]['space_id']),rule=r,family=rules.RULE_FAMILY[r],kind='design_prior') for i,j,r in e],c
def edge_set(edges):return {(e['source'],e['target'],e['rule'],e['family']) for e in edges}
def proxy_buckets(nodes):
 buckets=collections.defaultdict(list)
 for n in nodes:
  if n['group_key'] is not None:buckets[tuple(n['group_key'])].append(n['space_id'])
 return [dict(scope=k[0],functional_zone=k[1],member_space_ids=sorted(v),status='semantic_category_bucket_not_department_instance') for k,v in sorted(buckets.items())]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=pathlib.Path,required=True);ap.add_argument('--output',type=pathlib.Path,required=True);ap.add_argument('--ids',nargs='*');a=ap.parse_args()
 root=a.root.resolve();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False);(out/'observed').mkdir();(out/'design_proxy').mkdir()
 ds=root/'m-MediGraph/datasets';geom=root/'p-平面标注与数据处理/geometry-v1-20261225/full'
 sys.path.insert(0,str(root/'m-MediGraph/data_processing'))
 from semantics_p1 import index_names,extract_space
 import prior_rules_p1 as rules
 m=read(ds/'manifest.json');tax=read(ds/'taxonomy.json');dec=read(ds/'semantic_decisions.json');split=read(ds/'splits.json');gm=read(geom/'manifest.json');assert gm['succeeded']==110 and gm['sources_unchanged'];assert tax['version']=='0.4.0'
 assert all(sha(ds/f)==h for f,h in split['assets_sha256'].items())
 assert all(sha(root/f)==h for f,h in read(geom/'source-freeze.json').items())
 sem=collections.defaultdict(dict)
 for r in rows(ds/'space_semantics.jsonl'):sem[r['sample_id']][r['space_id']]=r
 prior={r['sample_id']:r for r in rows(ds/'prior_graph/graphs.jsonl')};parts={sid:k for k,v in split['partitions'].items() for sid in v};groups={sid:g for g,v in split['source_groups'].items() for sid in v};gindex={g['id']:g for g in gm['samples']};names=index_names(dec['name_review'])
 freeze={str((ds/f).relative_to(root)):sha(ds/f) for f in split['assets_sha256']}
 for p in [ds/'semantic_decisions.json',ds/'splits.json',geom/'manifest.json',geom/'source-freeze.json',root/'m-MediGraph/data_processing/semantics_p1.py',root/'m-MediGraph/data_processing/prior_rules_p1.py']:freeze[str(p.relative_to(root))]=sha(p)
 stats=[];all_proxy_fields=collections.Counter();all_obs_fields=collections.Counter()
 for s in m['samples']:
  sid=s['sample_id']
  if a.ids and sid not in a.ids:continue
  gp=geom/sid/'geometry.json';assert sha(gp)==gindex[sid]['files']['geometry.json'];freeze[str(gp.relative_to(root))]=sha(gp)
  d=read(gp);base=d['spaces'];index={x['id'] for x in base};sr=sem[sid];assert set(sr)==index and set(prior[sid]['space_ids'])==index
  svg_path=root/s['files']['svg']['path'];assert sha(svg_path)==s['files']['svg']['sha256'];freeze[str(svg_path.relative_to(root))]=sha(svg_path)
  reg=observed_regions(svg_path,sid,index,dec);context=historical_context(sid,base,dec)
  memberships=collections.defaultdict(list)
  for r in reg:
   for q in r['member_space_ids']:memberships[q].append(r['region_id'])
  nodes=[dict(space_id=b['id'],geometry=b,semantics=sr[b['id']],observed_region_ids=sorted(memberships[b['id']]),department_instance_id=None) for b in base]
  # Classification namespace separate from region identifiers.
  assert all(r['region_id'].startswith('obs:svg:') for r in reg)
  floor=dict(observed_coverage_bounds_px=d['annotation_bounds_px'],observed_polygon_area_sum_px2=d['annotated_polygon_area_sum_px2'],observed_polygon_union_area_px2=d['annotated_union_area_px2'],coverage_not_building_envelope=True,building_envelope=None,courtyard_void_classification=None,column_grid=None,metric_scale=None,organization_mode=None,organization_mode_status='unlabelled',mode_vocabulary=['厅式','街巷式','医院街式','庭廊式','板块式','组团式'],floor=d['floor'],sample_class=d['sample_class'])
  obs=dict(schema='mediplan.hierarchy.observed.v1',sample_id=sid,partition=parts[sid],source_group=groups[sid],taxonomy_version=tax['version'],source=dict(geometry=str(gp.relative_to(root)),geometry_sha256=sha(gp),svg=s['files']['svg'],semantics_sha256=sha(ds/'space_semantics.jsonl')),nodes=nodes,regions=reg,regions_available=bool(reg),historical_context=context,floor=floor,raw_typed_relations=d['raw_typed_relations'],frozen_reviewed_direct_access=d['frozen_reviewed_direct_access'],frozen_supervision_scope=d['frozen_supervision_scope'],frozen_prior_graph=prior[sid])
  inventory=[dict(space_id=b['id'],name=sr[b['id']]['raw']['name'],type=sr[b['id']]['raw']['type'],level=sr[b['id']]['raw']['level']) for b in base]
  pn=design_nodes(inventory,dec,names,extract_space);pe,tr=design_edges(pn,rules)
  # Invariance of existing rules to permutation and addition of forbidden context to inventory.
  rev=design_nodes(list(reversed(inventory)),dec,names,extract_space);re,_=design_edges(rev,rules);assert edge_set(pe)==edge_set(re)
  contaminated=[dict(v,scope='emergency',polygon_px=[[0,0]],observed_region_ids=['fake'],true_access=['bad'],position=123) for v in inventory]
  assert design_nodes(contaminated,dec,names,extract_space)==pn
  pxy=dict(schema='mediplan.hierarchy.design_proxy.v1',sample_id=sid,source_status='retrospective_room_inventory_proxy_not_real_pre_design_brief',taxonomy_version=tax['version'],prior_rules_version=rules.VERSION,allowed_fields=['space_id (join key only)','name','type','level'],explicit_scope_or_department_from_real_brief=False,nodes=pn,group_buckets=proxy_buckets(pn),edges=pe,truncated_by_degree_caps=tr)
  # Structural no-leak test on schema.
  for v in pxy['nodes']: assert set(v)=={'space_id','name','type','level','known','scope','functional_zone','department_instance_id','group_key','derivation_evidence'} and v['department_instance_id'] is None
  assert set(pxy)=={'schema','sample_id','source_status','taxonomy_version','prior_rules_version','allowed_fields','explicit_scope_or_department_from_real_brief','nodes','group_buckets','edges','truncated_by_degree_caps'}
  assert {v['space_id'] for v in pn}==index
  ob=out/'observed'/f'{sid}.json';pr=out/'design_proxy'/f'{sid}.json';write(ob,obs);write(pr,pxy)
  assert read(ob)==obs and read(pr)==pxy
  counts=collections.Counter(e['family'] for e in pe)
  for v in pn:
   for k in FIELDS:all_proxy_fields[(k,v[k])]+=1
  for v in nodes:
   for k in FIELDS:all_obs_fields[(k,v['semantics'][k])]+=1
  stats.append(dict(sample_id=sid,partition=parts[sid],source_group=groups[sid],nodes=len(nodes),regions=len(reg),region_members=sum(bool(v) for v in memberships.values()),contexts=len(context),raw_relation_count=len(d['raw_typed_relations']),reviewed_positive_count=len(d['frozen_reviewed_direct_access']['access']),proxy_prior_edges=len(pe),proxy_prior_families=dict(counts),files={'observed':sha(ob),'design_proxy':sha(pr)}))
 write(out/'manifest.json',dict(schema='mediplan.hierarchy.v1',taxonomy_version=tax['version'],prior_rules_version=rules.VERSION,samples=stats,partition_counts=dict(collections.Counter(x['partition'] for x in stats)),source_group_counts={k:len({x['source_group'] for x in stats if x['partition']==k}) for k in set(parts.values())},observed_semantic_counts={k:{v:n for (f,v),n in all_obs_fields.items() if f==k} for k in FIELDS},proxy_semantic_counts={k:{v:n for (f,v),n in all_proxy_fields.items() if f==k} for k in FIELDS},sources_unchanged=all(sha(root/f)==v for f,v in freeze.items()),checks=['frozen source hashes','source/geometry ids exact','observed region member validity','proxy allowlist/geometry contamination invariance','proxy edge permutation invariance','JSON round trip','split unchanged']))
 write(out/'source-freeze.json',freeze)
 print(json.dumps(dict(samples=len(stats),nodes=sum(x['nodes'] for x in stats),region_samples=sum(x['regions']>0 for x in stats),regions=sum(x['regions'] for x in stats),region_members=sum(x['region_members'] for x in stats),contexts=sum(x['contexts'] for x in stats),proxy_edges=sum(x['proxy_prior_edges'] for x in stats),raw_relations=sum(x['raw_relation_count'] for x in stats),reviewed_positives=sum(x['reviewed_positive_count'] for x in stats),proxy_unknown_scope=all_proxy_fields[('scope','unknown')],proxy_unknown_zone=all_proxy_fields[('functional_zone','unknown')]),ensure_ascii=False))
if __name__=='__main__':main()

