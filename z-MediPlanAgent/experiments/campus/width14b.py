from .frozen14b import *
from layout_engine.reservation_proof import InterfaceProof
if __name__=='__main__':
 p=InterfaceProof(setup(2))
 core=read(work/'certificate2.json')['core']
 unit,=[k.split('/',1)[1]for k in core if k.startswith('envelope/')]
 trace=[]
 lo=p.caps[unit];hi=110
 for n in range(7):
  t=hi if not n else (lo+hi)//2
  p.caps[unit]=t
  s,c=p.check(core,True,1.2)
  print(t,s,c)
  trace.append((t,s,c))
  if s=='INFEASIBLE':lo=t
  elif s=='OPTIMAL':hi=t
  else:break
  if hi-lo<=1:break
 save('width',dict(unit=unit,trace=trace,minimum_dm=lo+1))
