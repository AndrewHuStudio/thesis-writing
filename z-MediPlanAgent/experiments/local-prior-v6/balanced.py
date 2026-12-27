"""Frozen follow-up: compact balanced three-face same chain, not mere rotation."""
from pathlib import Path
import inspect,sys
import compact as K
import v6 as A
from unittest.mock import patch
P=Path(__file__).resolve().parent;OUT=P/'balanced';OUT.mkdir(exist_ok=True)
s=inspect.getsource(K.local_options).replace("if form=='adjacent_face':m.add(sum(row)>=2).only_enforce_if(q)","if form in ('adjacent_face','balanced'):m.add(sum(row)>=2).only_enforce_if(q)").replace("if form=='three_face':m.add(sum(occ)==3)","if form in ('three_face','balanced'):m.add(sum(occ)==3)").replace('max_time_in_seconds=12','max_time_in_seconds=24')
env=dict(K.__dict__);exec(compile(s,'<balanced-local>','exec'),env)
s2=inspect.getsource(A.faces).replace("if style=='adjacent_face':m.add(sum(row)>=2).only_enforce_if(q)","if style in ('adjacent_face','balanced'):m.add(sum(row)>=2).only_enforce_if(q)").replace("if style=='three_face':m.add(sum(occ)>=3)","if style in ('three_face','balanced'):m.add(sum(occ)>=3)")
env2=dict(A.__dict__);exec(compile(s2,'<balanced-refine>','exec'),env2)
K.FORM='balanced';A.P=OUT
with patch.object(K,'local_options',env['local_options']),patch.object(A,'faces',env2['faces']),patch.object(A,'initial_adapter',lambda ref,trial:K.solve_init):
 A.execute('chain','balanced',42)
