from pathlib import Path
import ast,json,sys,copy,math,hashlib
from collections import defaultdict,deque
from shapely import box
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure,fingerprint
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
from layout_engine.boundaries import enclosure
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
P5=P.parent/'local-prior-v5';src=ast.parse((P5/'readback.py').read_text(encoding='utf-8-sig'))
ns=dict(globals());exec(compile(ast.Module(body=[z for z in src.body if isinstance(z,ast.FunctionDef) and z.name=='validate_complex'],type_ignores=[]),'<original-independent-cell-certificate>','exec'),ns)
task=read(P.parent/'local-prior-v2/caseB_input.json')['problem'];checks=[]
for path in [*P.glob('*/*.json'),*P.glob('*face*.json')]:
 r=read(path)
 if 'scenario' not in r:continue
 if 'readback' not in r:continue
 shape,style,seed=r['scenario'];base=read(P5/f'{shape}_complex_adaptive.json');p=r['study']['trials'][0]['plan'];o=r['topology']['intent'];reference=base['study']['trials'][0]['plan']
 assert o==base['topology']['intent'];assert fingerprint(task)==r['contract']['task_sha'];assert p['access']==reference['access'];assert p['grid']==reference['grid']
 assert not measure(task,o,p)['errors'];assert not journeys(task,o,p)[1];assert not any(link_report(o,p)[k] for k in ['missing','additional','forbidden','unapproved'])
 e=enclosure(p);assert e['unassigned_m2']==0 and not e['wall_cavities_m2']
 ns['REF']={'study':r['initial']};proof=r['readback']['cell_complex'];certificate=ns['validate_complex'](proof,p)
 bad=copy.deepcopy(proof)
 for i,c in enumerate(bad['categories']):
  if c[2]=='inside' and proof['lines'][0][c[0]]!=proof['lines'][0][c[0]+1] and proof['lines'][1][c[1]]!=proof['lines'][1][c[1]+1]:
   c[2]='outside';break
 try:ns['validate_complex'](bad,p)
 except AssertionError:pass
 else:raise AssertionError('certificate corruption not detected')
 dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
 assert dp(p)==dp(reference)
 widths=[]
 for k,v in r['readback']['width']['widths'].items():
  b=p['boxes']['$hall' if k=='FOY' else k];z=box(b[0]+.1,b[1]+.1,b[2]-.1,b[3]-.1);assert not any(z.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in p['columns']);assert min(b[2]-b[0],b[3]-b[1])-.2-2*v['seat_bands_m_each']>=3-1e-8
  widths.append(k)
 checks.append(dict(path=str(path.relative_to(P)),certificate=certificate,same_topology=True,same_grid=True,same_access_and_door_types=True,geometry_and_routes_valid=True,corrupted_certificate_rejected=True,rooms_width_checked=widths,public_opening_widths=[x['width'] for x in p['doors'] if x['kind']=='open']))
assert checks,'no verified output'
(P/'qa.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8');print('PASS',checks)
