"""Correction: exact Euclidean door spacing instead of conservative Chebyshev proxy."""
from pathlib import Path
import inspect,json,copy
from unittest.mock import patch
import budget as B
P=Path(__file__).resolve().parent;OUT=P/'corrected';OUT.mkdir(exist_ok=True)
src=inspect.getsource(B.opening_constraints)
# Do not fix rounded warm door centers when completing known valid geometric hint.
a=src.index('  old=next(');b=src.index(' # Door pairs')
src=src[:a]+src[b:]
a=src.index('  minimum=math.ceil((w+v)/2+1)')
src=src[:a]+'''
  minimum=(w+v)/2+1
  dx=m.new_int_var(-1000,1000,'door_dx');dy=m.new_int_var(-1000,1000,'door_dy');m.add(dx==x-u);m.add(dy==y-z)
  xx=m.new_int_var(0,1000000,'door_dx2');yy=m.new_int_var(0,1000000,'door_dy2');m.add_multiplication_equality(xx,[dx,dx]);m.add_multiplication_equality(yy,[dy,dy]);m.add(xx+yy>=math.ceil(minimum*minimum-1e-8))
'''
q=dict(B.__dict__);exec(compile(src,'<exact-door-spacing>','exec'),q)
spec=[dict(B.spec[0]),dict(B.spec[4])];spec[0]['id']='ring27_corrected_s42';spec[1]['id']='ring24_corrected_s42'
(OUT/'protocol.json').write_text(json.dumps(dict(scenarios=spec,seconds_each=65,change='actual Euclidean opening-center spacing, no rounded door position hints; exact same constraints/budget/seed/geometry and original actual review; separate correction'),indent=2),encoding='utf8')
B.env['write']=lambda n,d:(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
with patch.object(B,'opening_constraints',q['opening_constraints']):
 for r in spec:
  print('CORRECTED START',r,flush=True);B.env['run'](r)
