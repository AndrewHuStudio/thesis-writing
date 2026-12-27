"""100+ room historical synthetic pressure commission, original actual Layout14 path."""
from pathlib import Path
import sys,json,time
from unittest.mock import patch
from shapely.geometry import box
from shapely.ops import unary_union
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from experiments.layout12.commissions import questions
from tools.layout14.framework import prepare
import tools.layout14.generate as G
# Import module rather than package method.
import importlib
G=importlib.import_module('tools.layout14.generate')
raw=questions()['Campus'];case=prepare(raw);target=case['brief']['target_gross'];cap=round(target*1.15,2)
out=dict(scope='prior research synthetic commissioning task, not a new hospital or blind task; existing actual Layout14 generator, not a claim of v8 full dynamic solve',request=raw,prepared=case,budget=dict(derived_target=target,research_cap=cap,source='programmatic schedule and prior 0.64 net/gross assumption'),attempts=[])
orig=G.certify
def enforce(c,rows):
 # Reject actual candidate construction before route/plan issue if its allocated footprint exceeds the frozen study cap.
 geom=unary_union([box(*r['box']) for r in rows]);shell=geom.buffer(.16,join_style='mitre').area
 out['attempts'].append(dict(room_rows=len(rows),gross_union=geom.area,estimated_wall_shell=shell,within_budget=shell<=cap))
 if shell>cap:raise ValueError('research area budget exceeded during candidate generation')
 return orig(c,rows)
start=time.monotonic()
try:
 with patch.object(G,'certify',enforce):res=G.generate(raw,'forum','joint',True,False)
 out['result']=res
except Exception as exc:out['error']=type(exc).__name__+': '+str(exc)
out['elapsed_seconds']=round(time.monotonic()-start,2)
(P/'campus100_pressure.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print('CAMPUS',case['brief']['rooms'],len(case['schedule']),target,cap,out['elapsed_seconds'],out.get('error'),out.get('result',{}).get('ok'),out.get('result',{}).get('issues',[])[:8],flush=True)
