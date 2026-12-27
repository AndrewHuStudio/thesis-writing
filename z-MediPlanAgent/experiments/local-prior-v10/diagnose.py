"""Read-only solver diagnosis of the immediately infeasible first mask."""
import inspect,copy,json
from pathlib import Path
import unified as U
P=Path(__file__).resolve().parent;src=inspect.getsource(U.build)
mods=[
 ('original',src),
 ('no_door_spacing',src[:src.index(' # Exact Euclidean spacing')]+src[src.index(' m.minimize(sum(cost))'):]),
 ('no_added_width',src.replace('short,low,cap,ratio=spec(k);','short,low,cap,ratio=spec(k);short=SIZES[k]["short"];')),
 ('allow_zero_axis_strips',src.replace('m.add(z>=rows[i-1]+1)','m.add(z>=rows[i-1])').replace('h=m.new_int_var(1,axis[-1]-axis[0]+2*radius','h=m.new_int_var(0,axis[-1]-axis[0]+2*radius')),
]
rows=[]
for name,t in mods:
 env=dict(U.__dict__);exec(compile(t,'<diagnostic>','exec'),env)
 try:
  m,*_=env['build'](U.SPEC[1]);s=U.cp.CpSolver();s.parameters.max_time_in_seconds=12;s.parameters.num_search_workers=4;status=s.solve(m);rows.append(dict(label=name,status=s.status_name(status),seconds=s.wall_time));print('DIAG',name,s.status_name(status),flush=True)
 except Exception as exc:rows.append(dict(label=name,error=str(exc)))
(P/'infeasible_diagnostic.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
