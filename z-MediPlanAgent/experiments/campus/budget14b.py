from .frozen14b import *
from layout_engine.layer_search import reserve
if __name__=='__main__':
 for j in (2,1):
  d=setup(j)
  ctrl=hist['ground_study',j]['trials'][0]['control']|dict(brief09=True,estimate_groups=True,reserve_search=True)
  t,_=reserve(d['effective'],d['graph'],d['sizes'],d['concept'],ctrl)
  print(j,t['status'],t.get('total_deterministic'),t.get('state',{}).get('_CARE_CARE05_0'))
  save('budget'+str(j),t)
