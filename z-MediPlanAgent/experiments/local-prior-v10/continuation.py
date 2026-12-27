"""Whole-floor CP continuation from best genuine dynamic candidate, not manually patched geometry."""
from pathlib import Path
import copy,json
import unified as U
P=Path(__file__).resolve().parent
r=U.read(P/'dynamic_seed42.json');audit=U.read(P/'pool_audit42.json')
chosen=[audit['all'][0]['index'],next(x['index'] for x in audit['all'] if x['residual']>audit['all'][0]['residual']+1e-6)]
spec=[dict(id='continuation42',seed=42,radius_dm=20,index_radius=2,seconds=85),dict(id='continuation44',seed=44,radius_dm=25,index_radius=2,seconds=85)]
U.write('continuation_protocol.json',dict(source='two genuine best stored geometry candidates from dynamic42, selected by predefined real residual then original objective; all 60 spaces still variable; no manual fill',indices=chosen,scenarios=spec,goal='explicit whole-floor occupancy mask around remaining measured undesigned residual; task and actual verification unchanged, same 2550 cap'))
original=U.REF
for i,s in zip(chosen,spec):
 v=r['solutions_geometry'][i];U.REF=dict(boxes=v['boxes'],doors=v['doors'],pitch=U.C['pitch'],reference_pitch=U.C['pitch'],courts=[])
 e=U.enclosure(U.REF|dict(doors=[z|dict(kind='entry') for z in v['doors'] if z['kind']=='interface']))
 U.ROW=dict(gaps=e['voids'],enclosure=e);U.write(s['id']+'_reference.json',dict(candidate_index=i,plan=U.REF,enclosure=e));print('CONTINUATION',s['id'],e['unassigned_m2'],flush=True);U.run(s)
