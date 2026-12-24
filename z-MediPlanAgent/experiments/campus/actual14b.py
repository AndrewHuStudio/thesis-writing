from .frozen14b import *
from unittest.mock import patch
from layout_engine import layer_search as ls
from copy import deepcopy
from layout_engine.floor_concept import compile_mass as original
def exact(g,s,c):
 graph,spans,un=original(g,s,c)
 spans={k:(s[un[k][0]] if k in un and len(un[k])==1 else z)for k,z in spans.items()}
 return graph,spans,un
def run(j,d,label,fn):
 ctrl=hist['ground_study',j]['trials'][0]['control']|dict(brief09=True,estimate_groups=True,reserve_search=True)
 with patch.object(ls,'compile_mass',fn):
  coarse,un=ls.reserve(d['effective'],d['graph'],d['sizes'],d['concept'],ctrl)
 print(j,label,coarse['status'],round(coarse['seconds'],2),coarse.get('state',{}).get('_CARE_CARE05_0'))
 return coarse
if __name__=='__main__':
 out={}
 for j in (2,1):
  d=setup(j)
  out['base'+str(j)]=run(j,d,'base',original)
  out['single'+str(j)]=run(j,d,'single',exact)
  for name in (['plate','before']if j==2 else ['before']):
   dd=deepcopy(d);dd['concept']['form']['spec'][name]=[]
   out[name+str(j)]=run(j,dd,name,exact)
  save('realreserve'+str(j),out)
