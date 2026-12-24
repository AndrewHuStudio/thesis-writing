"""Replay the archived Layout tool contract without ever executing an agent or writing the old project."""
from .frozen14b import *
from agents.brief_design import layout
from layout_engine.floor_concept import compile_mass as original
from layout_engine import layer_search as ls
from unittest.mock import patch
from copy import deepcopy

def source(j,org=None):
 def get(keys):
  out={}
  for k in keys:
   n={'project':1,'design_brief':1,'ground_organization':j,'ground_study':j-1}.get(k,0)
   out[k]=(n,deepcopy(org if k=='ground_organization' and org is not None else hist.get((k,n))))
  return out
 return get

def execute(j,name,org=None):
 a=args([27,38][j-1])
 if org:a['decision']='离线单因素模拟授权，仅测试新组织。'
 out=layout(a,source(j,org),contacts='rank',reserve_search=True)
 ref=org or hist['ground_organization',j]
 assert out['search'][0]['solver']['compiled']==ref['graph_preview']['graph']
 assert out['sources']['ground_organization']==j and out['intent']['binding']==ref['intent']['binding']
 save(name,out)
 sol=out['search'][0]['solver']
 print(name,sol['coarse']['status'],out['trials'][0]['errors'][:4],len(sol.get('locals',{})),[(t['position']['status'],t['errors'][:1])for t in sol['events']])
 log(name+' 真实 Layout 工具本机回放。预留 '+sol['coarse']['status']+'，后续 '+str(out['trials'][0]['errors'][:4]))
 return out
if __name__=='__main__' and sys.argv[1:]==['raw_single']:
 from .actual14b import exact
 with patch.object(ls,'compile_mass',exact):
  execute(2,'raw_single')
