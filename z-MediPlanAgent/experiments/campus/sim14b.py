from .formal14b import *
from agents.brief_design import organize
from tools.decisions13 import proposal
from tools.campus_patterns import patterns

def revised(r1=None):
 def get(keys):
  out=source(2)(keys)
  if 'ground_organization'in keys:out['ground_organization']=(1,hist['ground_organization',1])
  if 'ground_study' in keys and r1:out['ground_study']=(1,r1)
  return out
 a=args(35)
 if r1:a['feedback']['receipt']=fingerprint(r1['response'])
 a['decision']='研究者离线单因素修订。保留两端接入和全部房间，仅让护理与内科沿主轴的相对先后由求解协同决定。'
 order=a['concept']['geometry']['order']
 assert (order[1]['first'],order[1]['second'])==('CAREH','IMH')
 order.pop(1)
 result=organize(proposal(a,get),get,prior=patterns())
 assert result['graph_preview']['graph']==hist['ground_organization',2]['graph_preview']['graph']
 assert result['intent']['ranked']==hist['ground_organization',2]['intent']['ranked']
 return result
if __name__=='__main__':
 alt=revised()
 save('simulation-input',alt)
 execute(2,'simulation',alt)
