from pathlib import Path
import sys,math
P=Path(__file__).parent;sys.path.insert(0,str(P))
import pressure as Q
import cell_partition as C
r=Q.plan[0];p,t,ref,control=Q.source(r);warm=ref['study']['trials'][0]['plan']
m,R,origin,G=C.add_complex(p,ref['topology']['intent'],control,warm,t,r['style'])
meta=m._cell_meta;ax=meta['original_axis'];I=meta['index_vars'];pitch=round(control['pitch']*10)
count=0
for k in p['rooms']:
 idx=I[k];mins=[];maxs=[]
 for j in range(2):
  lo=idx[j].proto.domain[0];hi=idx[j+2].proto.domain[-1]
  mins.append(max(0,ax[j][lo]-25));maxs.append(min(ax[j][-1],ax[j][hi]+25))
 poss=[[i*pitch for i in range(math.floor(ax[j][-1]/pitch)+1) if mins[j]-2<=i*pitch<=maxs[j]+2] for j in range(2)]
 count+=len(poss[0])*len(poss[1])
 print(k,[list(z.proto.domain) for z in idx],mins,maxs,poss)
print('actual count',count,'axes',ax)

