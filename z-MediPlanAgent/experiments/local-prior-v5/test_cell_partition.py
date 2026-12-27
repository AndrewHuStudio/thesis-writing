import sys,runpy,copy
from pathlib import Path
import pytest
P=Path(__file__).parent;sys.path.insert(0,str(P))
import cell_partition as cell
from shapely import box,union_all
def test_actual_certificates_and_reject_corruption():
 ns=runpy.run_path(str(P/'readback.py'))
 r=cell.read5(P/'chain_complex_adaptive.json')
 plan=r['study']['trials'][0]['plan'];proof=r['readback']['cell_complex']
 v=ns['validate_complex'];v.__globals__['REF']=cell.task_ref('chain')
 assert v(proof,plan)['all_outside_reaches_boundary']
 bad=copy.deepcopy(proof)
 for c in bad['categories']:
  i,j,k=c
  if k=='inside' and proof['lines'][0][i]!=proof['lines'][0][i+1] and proof['lines'][1][j]!=proof['lines'][1][j+1]:
   c[2]='outside';break
 with pytest.raises(AssertionError):v(bad,plan)
def test_explicit_outside_reservation_not_inferred():
 ref=cell.task_ref('ring')['study']['trials'][0]['plan'];task=cell.TASK;trial=cell.V.contract('ring')
 plain=cell.cell_mask(task,ref,trial);assert plain['reserved_count']==0
 # Pick a wholly unoccupied existing exterior tile, explicitly reserve for interface test only.
 occupied=union_all([box(*r) for r in ref['boxes'].values()])
 for i,j,c in plain['cells']:
  if c!='outside':continue
  X,Y=plain['axis'];o=plain['origin']
  b=[(X[i]+o[0])/10,(Y[j]+o[1])/10,(X[i+1]+o[0])/10,(Y[j+1]+o[1])/10]
  z=box(*b)
  if z.area>=1 and z.intersection(occupied).area<1e-6:break
 else:raise AssertionError('no outside tile')
 revised=copy.deepcopy(trial);revised['intent']['outdoor_reserved']=[dict(id='explicit_test',use='court',evidence='synthetic QA only',polygon_m=[list(x) for x in z.exterior.coords])]
 mask=cell.cell_mask(task,ref,revised);assert mask['reserved_count']==1 and any(c[2]=='reserved' for c in mask['cells'])
 assert cell.apply_reserved_court({},dict(reserved_specs=revised['intent']['outdoor_reserved']))['court']==list(z.bounds)
 # An explicit reserve cannot silently erase existing occupied rooms in the warm start.
 rr=box(*next(iter(ref['boxes'].values())));revised['intent']['outdoor_reserved'][0]['polygon_m']=[list(x) for x in rr.exterior.coords]
 with pytest.raises(ValueError):cell.cell_mask(task,ref,revised)

