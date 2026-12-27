import sys
sys.path.insert(0,'experiments/codex-layout-independent-1226')
from replay import *
from agents.layer_design import variants
from tools.commission_floor import compile_floor
from layout_engine.floor_concept import compile_mass,owner
def inputs(n,v=0):
 f,a=source(n)
 b=f['design_brief'][1];i=f['ground_organization'][1]['intent']
 d=compile_floor(b['problem'],i) if n==193 else next(d for d,r in variants(i,b) if d and (r['variant']==v or n==80))
 return d.get('effective',d.get('problem',b['problem'])),d

from layout_engine.layer_search import local_options
def generate(n,v=0):
 p,d=inputs(n,v)
 g=d["graph"];sizes=d["sizes"]; c=d["concept"]
 _,_,units=compile_mass(g,sizes,c)
 ctl=dict(seed={46:11,80:20260407,193:17}[n],local=.12 if n==193 else .32,
          pitch=c["pitch"],stretch=1,solver_mode="site-capacity/1",commission_id_contract=n==193)
 opts,_=local_options(g,sizes,units,None,ctl)
 return opts
if __name__=="__main__":
 for n in (46,193,80):
  opts=generate(n)
  save(OUT/sys.argv[1]/f"{n}-inventory.json",opts)
  print(n, len(opts),flush=True)
