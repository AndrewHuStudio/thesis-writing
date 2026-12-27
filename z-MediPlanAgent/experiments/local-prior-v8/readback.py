from pathlib import Path
import sys,json,ast,copy,math
from collections import defaultdict,deque,Counter
from itertools import combinations
from shapely import box,union_all
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
from layout_engine.boundaries import enclosure
from layout_engine.openings import common
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
P5=P.parent/'local-prior-v5';P6=P.parent/'local-prior-v6';P7=P.parent/'local-prior-v7';src=ast.parse((P7/'readback.py').read_text(encoding='utf-8-sig'));env=dict(globals());exec(compile(ast.Module(body=[a for a in src.body if isinstance(a,ast.FunctionDef) and a.name in ('arch','picture')],type_ignores=[]),'<v7-readback>', 'exec'),env)
src=ast.parse((P5/'readback.py').read_text(encoding='utf-8-sig'));ns=dict(globals());exec(compile(ast.Module(body=[a for a in src.body if isinstance(a,ast.FunctionDef) and a.name=='validate_complex'],type_ignores=[]),'<v5-cell-proof>', 'exec'),ns)
results=[]
for f in sorted([*P.glob('ring*.json'),*P.glob('chain*.json'),*(P/'corrected').glob('*s42.json')]):
 r=read(f)
 if 'scenario' not in r:continue
 sc=r['scenario'];ref=read(P.parent/r['reference_file']);p=read(P.parent/'local-prior-v2'/('caseA_input.json' if sc['ref'].startswith('new24') else 'caseB_input.json'))['problem'];o=r['topology']['intent'];b=ref['study']['trials'][0];a0=env['arch'](p,o,b['plan'],b['usage']);row=dict(file=str(f.relative_to(P)),scenario=sc,base=a0,errors=r.get('errors'))
 tr=r.get('study',{}).get('trials',[{}])[0];row['solver']=[{k:v for k,v in a.items() if k!='tested'} for a in tr.get('trace',[])]
 if 'readback' not in r:results.append(row);continue
 pl=tr['plan'];proof=r['readback']['cell_complex'];ns['REF']=ref;cert=ns['validate_complex'](proof,pl);a=env['arch'](p,o,pl,tr['usage']);occ=union_all([box(*z) for z in pl['boxes'].values()])
 assert abs(occ.length-proof['perimeter_m'])<1e-5;assert a['footprint']<=proof['shell_upper_m2']+.001<=sc['gross_cap']+.002;assert occ.buffer(.16,join_style='mitre').area<=proof['shell_upper_m2']+1e-7
 assert not a['unassigned'] and not a['wall_cavities'] and not a['overlap'];assert all(x['posts']==0 and x['continuous_core_no_posts']>=3-1e-7 for x in a['width'].values());assert all(x['width']>=2.4 for x in a['public_openings'])
 assert o==ref['topology']['intent'] and pl['grid']==b['plan']['grid'] and pl['access']==b['plan']['access']
 dp=lambda z:sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry');assert dp(pl)==dp(b['plan'])
 bad=copy.deepcopy(proof)
 for c in bad['categories']:
  i,j,k=c
  if k=='inside' and proof['lines'][0][i]!=proof['lines'][0][i+1] and proof['lines'][1][j]!=proof['lines'][1][j+1]:c[2]='outside';break
 try:ns['validate_complex'](bad,pl)
 except AssertionError:pass
 else:raise AssertionError('corrupt proof accepted')
 a.update(certificate=cert,shell_upper=proof['shell_upper_m2'],perimeter=proof['perimeter_m'],gross_verified=True,same_topology_grid_door_types=True,corrupted_certificate_rejected=True)
 row['result']=a;results.append(row);env['picture'](P/(f.stem+'_comparison.png'),[('真实参考',b['plan'],a0),('V8 面积预算实际通过',pl,a)])
(P/'readback.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
print([(r['file'],r.get('errors'),(r['result']['footprint'],r['result']['shell_upper'],r['result']['bbox_occupancy'],r['result']['certificate']['positive_indoor']) if 'result' in r else None) for r in results])
