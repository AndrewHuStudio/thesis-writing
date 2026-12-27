from run import *
# Structural-capability diagnostic; not selecting final strategy by geometry.
# Examine fixed strata (3 nodes rooted star, rooted chain, triangle), both rankings.
for name in ['caseA','caseB']:
 doc=read(P/(name+'_input.json'));p=doc['problem'];pred=doc['prediction'];res=doc['proposals']
 for shape,root,cycles in [('star',2,0),('chain',1,0),('ring',2,1)]:
  rr=[r for r in res if len(r['structure']['public'])==3 and r['structure']['root_degree']==root and r['structure']['cycle_rank']==cycles]
  for mode in ['baseline','prior']:
   key='base' if mode=='baseline' else 'combined';r=min(rr,key=lambda x:(x[key],x['id']))
   print('START',name,shape,mode,r['structure'],flush=True)
   z=evaluate(p,pred,r,mode);write(f'{name}_{shape}_{mode}.json',z);print('DONE',name,shape,mode,z.get('errors','PASS'),z['seconds'],flush=True)

