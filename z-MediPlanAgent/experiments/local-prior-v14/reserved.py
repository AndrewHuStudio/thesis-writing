"""Third bounded upstream strategy: reserve actual continuous service spine before any pod placement."""
from macro import *
import inspect
def new_skeleton(kind):
 p,t,c=skeleton(kind)
 if kind=='court':
  for z in cells(2,16,5,1)|cells(30,16,5,1):p.add(z);t[z]='street'
  # More available frontage along the genuinely different ring's arms, not fixed room slots.
 back=cells(5,30,27,1)| (cells(17,27,1,3) if kind=='branch' else cells(18,28,1,2))
 assert not p&back and not c&back
 return p,t,c,back
def run(kind,seed):
 public,tags,court,back=new_skeleton(kind)
 cand={}
 for k in ('A','B','MAIN','TECH','H1','H2'):cand[k]=candidates(k,public,tags,court|back)
 cand['S']=[z for z in candidates('S',public,tags,court) if z['port'] in back and not(z['occ']&back)]
 # Canonical support option per actual position/port/domain, retain first valid truly solved local shape.
 for k in cand:
  seen=set();out=[]
  for z in cand[k]:
   key=(z['x'],z['y'],tuple(z['variant']['domain']),z['port'])
   if key in seen:continue
   seen.add(key);out.append(z)
  cand[k]=out
 print('RESERVED DOMAIN',kind,{k:len(v) for k,v in cand.items()},'public',len(public),'service',len(back),flush=True)
 src=inspect.getsource(macro)
 src=src.replace("public,tags,court=skeleton(kind);cand={k:candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')}","public,tags,court,back=new_skeleton(kind);cand=domains")
 src=src.replace("if k=='S':ports[v['port']].append(q)","if k=='S':ports[v['port']].append(q)")
 # Same CP clinical vicinity as soft objective; support distance enlarged to allow actual back-of-house continuous role network.
 src=src.replace("else sum(ds)<=32","else sum(ds)<=48")
 src=src.replace("service=service_tree(free,ports)","service=back if all(z in back for z in ports) and not used&back else None")
 src=src.replace("f'macro_{kind}_{seed}.json'","f'reserved_{kind}_{seed}.json'")
 src=src.replace("row=dict(choices","row=dict(choices")
 env=dict(globals());env['domains']=cand;exec(compile(src,'<reserved-service-macro>','exec'),env)
 env['macro'](kind,seed,80)
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
