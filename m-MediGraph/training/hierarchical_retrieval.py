"""Frozen typed RRF candidate policy, extracted from candidate-retrieval-v1 replay."""
import numpy as np
traffic={'corridor','hall','entrance','vestibule','vertical_core','waiting','registration','triage','service','pharmacy_counter'}
def mids(vals):
 order=np.argsort(-vals,kind='stable'); sv=vals[order]; cuts=np.r_[0,np.flatnonzero(sv[1:]!=sv[:-1])+1,len(vals)]
 rank=np.empty(len(vals));rank[order]=np.repeat((cuts[1:]+cuts[:-1]+1)/2,np.diff(cuts));return rank
def orderings(s,ij,ids,seed,doc):
 n=len(ids);m=len(ij);assert len(s)==m==n*(n-1)//2 and np.all(ij[:,0]<ij[:,1])
 # Uniform pseudo random keys tied to canonical room ID, never a ranking feature.
 rng=np.random.default_rng(seed+sum(ord(c) for c in doc['sample_id']))
 canonical=np.argsort(np.array(ids));canon_rank=np.empty(n,int);canon_rank[canonical]=np.arange(n)
 x=np.minimum(canon_rank[ij[:,0]],canon_rank[ij[:,1]]);z=np.maximum(canon_rank[ij[:,0]],canon_rank[ij[:,1]])
 tie=rng.permutation(m)[x*(2*n-x-1)//2+z-x-1]
 # Incident index via complete lexicographic pair structure, assert separately.
 a=np.zeros(m);b=a.copy()
 for node in range(n):
  oth=np.arange(n);lo=np.minimum(oth,node);hi=np.maximum(oth,node)
  q=(lo*(2*n-lo-1)//2+hi-lo-1)[oth!=node];r=mids(s[q]);first=ij[q,0]==node
  a[q[first]]=r[first];b[q[~first]]=r[~first]
 order={'global':np.lexsort((tie,-s)),'balanced':np.lexsort((tie,np.maximum(a,b),np.minimum(a,b))),'RRF':np.lexsort((tie,-(1/(5+a)+1/(5+b))))}
 dep=np.array([doc['rooms'][i].get('department_literal') or '' for i in ids]);typ=np.array([doc['rooms'][i]['type'] for i in ids])
 i,j=ij.T;cat=np.zeros(m,np.int8);cat[np.isin(typ[i],list(traffic))|np.isin(typ[j],list(traffic))]=2
 cat[(dep[i]!='')&(dep[i]==dep[j])]=1
 lookup={id:x for x,id in enumerate(ids)}
 for edge in doc['room_edges']:
  u,v=edge['source'],edge['target']; kinds={r['type'] for r in edge['relations']}
  if u not in lookup or v not in lookup:continue
  u,v=sorted([lookup[u],lookup[v]])
  if kinds&{'clinical_workflow','business','staff_support','logistics'} or (dep[u] and dep[v] and dep[u]!=dep[v]):
   cat[u*(2*n-u-1)//2+v-u-1]=3
 return order,cat
def select(orders,cat,st,B):
 if st!='typed_RRF':return orders[st][:B]
 o=orders['RRF'];base=o[:int(.8*B)]; keep=np.zeros(len(o),bool);keep[base]=True;need=B-len(base);q,r=divmod(need,3)
 picks=[base]
 for c in [1,2,3]:
  t=o[(cat[o]==c)&~keep[o]][:q+(c<=r)];picks.append(t);keep[t]=True
 tail=o[~keep[o]][:B-sum(map(len,picks))];picks.append(tail)
 return np.concatenate(picks)
