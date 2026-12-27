"""Third predeclared structural hypothesis: supported shared interfaces, real group positions free."""
from pathlib import Path
import sys,inspect
import structure_first as S
P=Path(__file__).resolve().parent
# Re-run the actual original coordinate function through same new guarded macro design.
# For every public-public opening, the actual shared wall itself must lie along a predeclared support line.
src=inspect.getsource(S.run)
src=src.replace("folder=P/f'phase{phase}_seed{seed}'","folder=P/f'interface_phase{phase}_seed{seed}'")
src=src.replace("  span=[]", """  for e in g['relations']:
   a,b=e['a'],e['b']
   if a not in c['hierarchy'] or b not in c['hierarchy'] or e['type']!='open':continue
   choices=[]
   for i in range(4):
    f=m.new_bool_var('shared_support_wall');m.add(rooms[a][i]==rooms[b][(i+2)%4]).only_enforce_if(f)
    m.add_bool_or(near(m,rooms[a][i],axes[i%2],6,'shared_grid')).only_enforce_if(f);choices.append(f)
   m.add_bool_or(choices)
  span=[]""")
src=src.replace("source='original project legal structural grid or independent metric phase; no v9/v10 plan coordinates'","source='same independent predeclared reference phase and shared public opening wall support-axis constraint; no old geometry fixed'")
env=dict(S.__dict__);exec(compile(src,'<interface-first>','exec'),env)
if __name__=='__main__':env['run'](int(sys.argv[1]),int(sys.argv[2]),False)
