"""All verified candidates, Pareto trade-offs without extra solve."""
from pathlib import Path
import json,ast,sys
from collections import Counter,defaultdict
from itertools import combinations
import joint as J
from joint import *
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;J.v6['audit'].__globals__['Counter']=Counter
src=ast.parse((P/'readback.py').read_text(encoding='utf-8-sig'));from shapely import box,union_all
env=dict(globals());exec(compile(ast.Module(body=[x for x in src.body if isinstance(x,ast.FunctionDef) and x.name in ('arch','picture')],type_ignores=[]),'<arch>', 'exec'),env)
allrows=[]
for f in sorted([*(P/'replay').glob('*.json'),*(P/'profile').glob('*profile*.json')]):
 r=J.read(f)
 if 'readback' not in r:continue
 ref=J.read(P.parent/r['reference_file']);p=ref.get('task',TASK);o=r['topology']['intent'];base=ref['study']['trials'][0];ba=env['arch'](p,o,base['plan'],base['usage']);rows=[]
 grp={k:g['name'] for g in o['groups'] for h in g['hubs'] for k in [h['name'],*h['rooms']]}
 for tr in r['study']['trials'][0]['trace']:
  for x in tr.get('tested',[]):
   if not x.get('plan_id') or x.get('rejected'):continue
   try:
    cv=x['cell_complex'];pl=V.materialize(p,o,x['bounds'],cv['origin'],grp);pl=C.apply_reserved_court(pl,cv)
    with patch.object(J.inter,'connect',J.connect):detail(p,o,pl,base['control']['pitch'],V.fixed_grid(p,pl,base['control']['pitch']));resolve_exterior(p,pl)
    u,pa=V.inspect(p,o,pl);q=env['arch'](p,o,pl,u);assert q['plan_id']==x['plan_id'];J.full_audit(p,o,pl);assert q['unassigned']==0 and not q['wall_cavities']
    q.update(objective=x['objective'],plan=pl);rows.append(q)
   except Exception as exc:print('RECHECK FAIL',x['plan_id'],exc)
 if not rows:continue
 # Report the full nondominated set using five separately meaningful quantities, not a single score.
 def key(q):return (-q['bbox_occupancy'],q['footprint'],q['staff'],q['patient'],-sum(z['shared_wall_m'] for z in q['actual_group_interface']))
 def dom(a,b):return all(x<=y+1e-8 for x,y in zip(key(a),key(b))) and any(x<y-1e-8 for x,y in zip(key(a),key(b)))
 front=[x for x in rows if not any(dom(y,x) for y in rows)];lean=min(front,key=lambda q:(q['footprint'],-q['bbox_occupancy'],q['staff']))
 route=min(front,key=lambda q:(q['staff'],q['patient'],-q['bbox_occupancy']))
 best=max(front,key=lambda q:(q['bbox_occupancy'],-q['footprint']))
 uniq={q['plan_id']:q for q in (lean,route,best)}
 out=dict(file=str(f.relative_to(P)),baseline=ba,n=len(rows),frontier=[q['plan_id'] for q in front],lean=lean['plan_id'],staff_short=route['plan_id'],compact=best['plan_id'],all=[{k:v for k,v in q.items() if k!='plan'} for q in rows])
 env['picture'](P/(f.stem+'_pareto.png'),[('原参考构形',base['plan'],ba),*[(('实际候选，体量优先' if q is lean else '实际候选，医护路径优先' if q is route else '实际候选，包络占用优先'),q['plan'],q) for q in uniq.values()]])
 for k,q in uniq.items():
  (P/('candidate_'+k[:12]+'.json')).write_text(json.dumps(dict(source=str(f.relative_to(P)),plan=q['plan'],audit={k:v for k,v in q.items() if k!='plan'}),ensure_ascii=False,indent=2),encoding='utf8')
 allrows.append(out);print('PARETO',f.name,'n',len(rows),'front',len(front),'baseline',key(ba),'lean',key(lean),'route',key(route),'compact',key(best))
(P/'pareto.json').write_text(json.dumps(allrows,ensure_ascii=False,indent=2),encoding='utf8')
