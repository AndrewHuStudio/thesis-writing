"""Verify the common geometry model accepts the actual v9 source when diagnostics remove new width/mask."""
from pathlib import Path
import inspect,json
import unified as U
P=Path(__file__).resolve().parent;s=inspect.getsource(U.build)
s=s.replace("m.add(sum(candidates)==int(kind=='inside'))","pass")
s=s.replace('short,low,cap,ratio=spec(k);','short,low,cap,ratio=spec(k);short=SIZES[k]["short"];')
s=s.replace('m.add(shell<=2550*10000);m.add(shell>=1450*10000);','')
s=s[:s.index(' # Exact Euclidean spacing')]+s[s.index(' m.minimize(sum(cost))'):]
mods=[('base_actual_no_mask_no_width',s),('no_gate_clear',s.replace('m.add_bool_or([q.Not(),*choices])','pass')),('no_form',s.replace('form_constrain(m,R,C)','pass'))]
rows=[]
for name,src in mods:
 env=dict(U.__dict__);exec(compile(src,'<baseline-diagnostic>','exec'),env)
 try:
  m,R,*_=env['build'](U.SPEC[1]);m.clear_hints()
  for k,b in R.items():
   for j,z in enumerate(b):m.add(z==round(U.REF['boxes'][k][j]*10))
  solver=U.cp.CpSolver();solver.parameters.max_time_in_seconds=10;solver.parameters.num_search_workers=4;st=solver.solve(m);rows.append(dict(tag=name,status=solver.status_name(st),seconds=solver.wall_time));print(name,solver.status_name(st),flush=True)
 except Exception as exc:rows.append(dict(tag=name,error=str(exc)))
(P/'warm_diagnostic.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
