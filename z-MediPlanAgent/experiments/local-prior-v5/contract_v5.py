from pathlib import Path
import json
from jsonschema import Draft202012Validator
P=Path(__file__).parent
base=json.loads((P.parent/'local-prior-v4/concept.schema.json').read_text(encoding='utf-8-sig'))
base['required'].append('mode_name')
base['properties']['mode_name']={'enum':['chain','ring']}
intent=base['properties']['intent']
intent['required'].append('cell_complex')
intent['properties']['cell_complex']={'type':'object','required':['ownership','exterior','reserve','line_index_radius','outer_shape'],'properties':{'ownership':{'const':'exactly_one_positive_inside_cell'},'exterior':{'const':'positive-face path to exterior'},'reserve':{'const':'explicit only'},'line_index_radius':{'enum':[0,1,2]},'outer_shape':{'type':'string'},'line_radius_dm':{'type':'integer','minimum':0,'maximum':50,'default':25}}}
res=intent['properties']['outdoor_reserved']['items']
res['required'].append('polygon_m')
res['properties']['polygon_m']={'type':'array','minItems':4,'items':{'type':'array','minItems':2,'maxItems':2,'items':{'type':'number'}}}
Draft202012Validator.check_schema(base);v=Draft202012Validator(base)
qa={}
for n in ['chain','ring']:
 for s in ['complex_shared','complex_adaptive']:
  r=json.loads((P/f'{n}_{s}.json').read_text(encoding='utf8'));v.validate(r['contract'])
  qa[n+'_'+s]=dict(schema_valid=True,line_index_radius=r['contract']['intent']['cell_complex']['line_index_radius'],reference_hash=r['contract']['warm_start_sha'],outdoor_reserved=r['contract']['intent']['outdoor_reserved'])
(P/'concept_v5.schema.json').write_text(json.dumps(base,ensure_ascii=False,indent=2),encoding='utf8')
(P/'concept_qa.json').write_text(json.dumps(qa,indent=2),encoding='utf8')
p=P/'cell_partition.py';s=p.read_text(encoding='utf8')
old="max_step=25;index_radius=0 if style=='complex_shared' else 1 if style=='complex_adaptive' else 2"
new="""spec_cfg=trial['intent']['cell_complex']
 max_step=spec_cfg.get('line_radius_dm',25);index_radius=spec_cfg['line_index_radius']
 if type(max_step) is not int or not 0<=max_step<=50 or index_radius not in (0,1,2):raise ValueError('invalid bounded cell search neighbourhood')"""
assert s.count(old)==1;s=s.replace(old,new);p.write_text(s,encoding='utf8')
print(qa)


