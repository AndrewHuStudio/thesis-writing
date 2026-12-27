"""Synthetic solver unit tests for area shell, collapsed shared axes, explicit courtyard, exact posts."""
from pathlib import Path
import sys,json
from shapely import box,union_all
from ortools.sat.python import cp_model as cp
P=Path(__file__).resolve().parent;sys.path.insert(0,str(P))
import budget as B
def fixed(m,q):return m.new_int_var(q,q,'fixed')
def shell_case(name,x,y,owned,cap):
 m=cp.CpModel();L=[[fixed(m,v) for v in a] for a in [x,y]];inside={};R={};geom=[]
 for i in range(len(x)-1):
  for j in range(len(y)-1):
   own=(i,j) in owned;inside[i,j]=m.new_bool_var('inside');m.add(inside[i,j]==int(own))
   if own:
    r=[x[i],y[j],x[i+1],y[j+1]];R[f'{i}/{j}']=[fixed(m,z) for z in r];geom.append(box(*[z/10 for z in r]))
 m._cell_meta=dict(line_vars=L,inside_vars=inside,original_axis=[x,y])
 B.shell_budget(m,R,dict(intent=dict(cell_complex=dict(line_radius_dm=30)),gross_target=cap,gross_cap=cap))
 s=cp.CpSolver();status=s.solve(m);occ=union_all(geom);actual=occ.buffer(.16,join_style='mitre').area
 if status in (cp.OPTIMAL,cp.FEASIBLE):
  peri=sum(s.value(q) for q in m._cell_meta['perimeter_vars'])/10;upper=s.value(m._cell_meta['shell_upper_var'])/10000
  assert abs(peri-occ.length)<1e-8 and actual<=upper+1e-8 and upper<=cap+1e-8
  return dict(name=name,status=s.status_name(status),actual=actual,upper=upper,perimeter=peri,cap=cap)
 return dict(name=name,status=s.status_name(status),actual=actual,cap=cap)
rows=[shell_case('L shape',[0,20,40],[0,20,40],{(0,0),(0,1),(1,0)},15),shell_case('collapsed shared stripe',[0,20,20,40],[0,20],{(0,0),(2,0)},11),shell_case('reserved courtyard',[0,20,40,60],[0,20,40,60],{(i,j) for i in range(3) for j in range(3)}-{(1,1)},37.3),shell_case('over cap infeasible',[0,20,40],[0,20,40],{(0,0),(0,1),(1,0)},14)]
assert all(r['status'] in ('OPTIMAL','FEASIBLE') for r in rows[:3]);assert rows[3]['status']=='INFEASIBLE'
# Actual grid post center(s) inside occupied union, including centers on shared walls.
m=cp.CpModel();axis=[[0,75,150],[0,60,100]];R={'A':[fixed(m,z) for z in [0,0,75,60]],'B':[fixed(m,z) for z in [75,0,150,100]]};I={'A':[fixed(m,z) for z in [0,0,1,1]],'B':[fixed(m,z) for z in [1,0,2,2]]};m._cell_meta=dict(original_axis=axis,index_vars=I)
p=dict(rooms={k:dict(area=1,cap=1000) for k in R});clear=B.exact_columns(m,R,p,dict(centres=[]),dict(pitch=7.5),dict(intent=dict(cell_complex=dict(line_radius_dm=0))))
s=cp.CpSolver();assert s.solve(m)==cp.OPTIMAL
rects={'A':box(0,0,7.5,6),'B':box(7.5,0,15,10)};whole=union_all(list(rects.values()));from shapely import Point
posts=union_all([box(x-.18,y-.18,x+.18,y+.18) for x in (0,7.5,15) for y in (0,7.5) if whole.covers(Point(x,y))])
for k,r in rects.items():
 actual=r.buffer(-.1,join_style='mitre').difference(posts).area;computed=s.value(clear[k])/10000
 assert abs(actual-computed)<1e-8,(actual,computed)
 rows.append(dict(name='exact posts '+k,actual=actual,computed=computed))
(P/'unit_qa.json').write_text(json.dumps(rows,indent=2),encoding='utf8');print('PASS',rows)
