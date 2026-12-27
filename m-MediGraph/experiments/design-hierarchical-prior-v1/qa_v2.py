"""Read-only independent validation of final v1/v2 graph outputs."""
from pathlib import Path
from collections import Counter
import json,sys
from build import HERE,BASE,CLEAN,HIER,FOLD,ResearchDataset,read_json,write,tp
from build_v2 import hist_by_source,fitted,graph_v2,INTEG
def edgekey(g):return {tp(e['source'],e['target']):e['relations'] for e in g['room_edges']}
def hierarchy(g):return {(e['source'],e['target'],e['type'],e['reason'],e['confidence']) for e in g['hierarchy_edges']}
def main():
 ds=ResearchDataset();rooms={};orig={};truth={}
 for p in sum((list(ds.plans(s)) for s in ('train','val','test')),[]):
  i=p.sample_id;cl=read_json(CLEAN/i/'display_geometry.json');ids={r['id'] for r in cl['rooms']}
  rooms[i]=[r for r in read_json(HIER/'design_proxy'/f'{i}.json')['nodes'] if r['space_id'] in ids]
  orig[i]={r['space_id']:r['baseline_semantics'] for r in read_json(INTEG/i/'integrated.json')['rooms']}
  truth[i]=({tp(p.space_ids[a],p.space_ids[b]) for a,b in p.positive_pairs if p.space_ids[a] in ids and p.space_ids[b] in ids},{tp(p.space_ids[a],p.space_ids[b]) for a,b in p.negative_pairs if p.space_ids[a] in ids and p.space_ids[b] in ids})
  assert not truth[i][0]&truth[i][1]
 fs=read_json(FOLD)['outer_folds'];count=0
 for k,te in enumerate(fs):
  tr=sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))
  hh=hist_by_source(tr,rooms,orig,ds);st=fitted(hh)
  assert set(hh).isdisjoint(ds.source_group(i) for i in te)
  for sid in te:
   n=rooms[sid];g,_=graph_v2(n,n,st)
   saved=read_json(HERE/'output-v2'/f'fold{k}'/'test'/f'{sid}.json')
   assert edgekey(g)==edgekey(saved) and hierarchy(g)==hierarchy(saved)
   # Full rebuild with target geometry/edge/region payload and reversed order.
   altered=[r|{'polygon_px':[[999,888]],'true_access_edges':['FAKE'],'observed_region_ids':['FAKE'],'candidate_group_id':'FAKE','suggested':{'zone':'Z99'}} for r in reversed(n)]
   q,_=graph_v2(altered,altered,st)
   assert edgekey(g)==edgekey(q) and hierarchy(g)==hierarchy(q)
   assert g['semantic_completion']==q['semantic_completion']
   # Candidate IDs fixed by the same indoor inventory; virtual IDs never in the room set.
   assert set(g['room_ids'])=={r['space_id'] for r in n}
   assert all(e['source'] in g['rooms'] and e['target'] in g['rooms'] for e in g['room_edges'])
   assert all(r['id'] not in g['rooms'] for r in g['virtual_nodes'])
   count+=1
 print('FULL REBUILD QA PASS',count,flush=True)
 write(HERE/'output-v2'/'qa_final.json',{'passed':count,'same_graph_after_fresh_rebuild':True,'reordered_node_and_forbidden_target_payload_invariant':True,'source_groups_disjoint':True,'room_virtual_id_separation':True,'frozen_positive_negative_disjoint':True,'source_nodes':sum(map(len,rooms.values())),'positive':sum(len(a) for a,b in truth.values()),'negative':sum(len(b) for a,b in truth.values())})
if __name__=='__main__':main()

