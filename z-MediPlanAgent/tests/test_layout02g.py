"""Offline checks on temporary stores and small, coordinate-free test programs."""
from copy import deepcopy

import pytest
pytest.importorskip('ortools')
from core.store import Store
from experiments.layout_scale_cases import publish_case
from experiments.layout02g_design import design
from experiments.layout02g_doors import shift
from experiments.layout02g_repair import evaluate
from experiments.layout02g_embed import solve
from experiments.layout02g_verify import inspect
from experiments.layout02f_use import adjust, evaluate as use_check
from experiments.layout02f_metrics import ledger
from tools.layout_contract import prepare_layout_input
from tools.layout_geometry.audit import audit_layout


@pytest.mark.parametrize('scale,mode,count',[(1,'street',2),(2,'court',5),(3,'cross',10)])
def test_side_wait_preserves_branch_and_openings(tmp_path,scale,mode,count):
    store=Store(tmp_path/'case.sqlite3')
    request,_=publish_case(store,scale)
    inp=prepare_layout_input(store,request)
    original=deepcopy(inp)
    layout,record=design(inp,mode,2026,True)
    assert not record['unplaced'] and len(record['side_wait'])==count
    types={s['id']:dict(type=s['semantics']['type'],name=s['name'])
           for s in inp['spatial_topology']['instances']}
    layout,_=adjust(layout,types)
    audit=audit_layout(store,layout)
    assert audit['status']=='passed' and inp==original
    assert all(o['status']=='valid' for o in audit['openings'])
    assert all(v['status']=='realized' for v in audit['circulation'])
    assert not use_check(layout,audit)['failures']
    area=ledger(layout,audit,record['reserved'])
    assert area['areas']['void']+area['areas']['thin_internal']<1e-6
    assert (area['areas']['court']>0)==(mode=='court')
    for k in record['side_wait']:
        group=next(v['group_id'] for v in audit['spaces'] if v['id']==k)
        rooms=[v for v in audit['spaces'] if v['group_id']==group]
        hall=next(v for v in rooms if v['type']=='hall')
        for room in rooms:
            if room['type'] in ('sterile_supply','waste_handling'):
                from experiments.layout_evidence import shape
                polys={v['id']:shape(v) for v in layout['spaces']}
                assert not polys[room['id']].touches(polys[hall['id']])


def program():
    return dict(types={'x':'consultation','y':'corridor','z':'hall'},
                scopes=dict(x='a',y='a',z='a'),areas=dict(x=144,y=192,z=200),
                edges=[['x','y'],['y','z']],entries=[['main','z']])


@pytest.mark.parametrize('improved',[False,True])
def test_no_reference_coordinates_needed(improved):
    d=program()
    rec=solve(d,{},improved,limit=.15)
    rec['metrics']=evaluate(d,rec,{},improved)
    assert inspect(d,rec)['reachable']==3
    revised=shift(d,rec)
    assert revised['after']['fit']>=revised['before']['fit']
    assert revised['plan']['boxes']==rec['boxes']


@pytest.mark.parametrize('fault',['missing','overlap','false_wall','entry','area'])
def test_review_does_not_trust_solver_status(fault):
    d=program()
    rec=solve(d,{},limit=.1)
    rec['metrics']=evaluate(d,rec,{},False)
    inspect(d,rec)
    doors=rec['metrics']['doors']
    if fault=='missing':
        doors.pop(0)
    if fault=='entry':
        doors[-1]['id']='other'
    if fault=='overlap':
        rec['boxes']['x'][:2]=rec['boxes']['y'][:2]
    if fault=='false_wall':
        doors[0]['segment']=[[0,0],[2,0]]
    if fault=='area':
        d['areas']['x']*=1.2
    with pytest.raises(AssertionError):
        inspect(d,rec)



def test_folded_hall_preserves_all_three_dual_doors():
    from experiments.layout02g_fold import folded
    d=dict(hub='h',entries=[['public','h']],types=dict(h='hall',c='corridor',a='consultation',
           b='consultation',d='consultation',e='office'),areas=dict(h=440,c=136,a=120,b=120,d=120,e=108),
           edges=[['h','c'],['h','e']]+[[room,hub] for room in 'abd' for hub in 'hc'])
    prior={k:dict(aspect=[1,1.4,2]) for k in d['types'].values()}
    result=folded(d,prior)
    assert result and len(result['polygons']['h'])==7
    assert inspect(d,result)['edges']==8


def test_dual_door_trial_preserves_both_neighbours():
    d=program()
    d['edges']=[['x','y'],['x','z']]
    d['areas']=dict(x=136,y=80,z=80)
    rec=dict(boxes=dict(x=[10,0,17,8],y=[0,0,10,8],z=[27,0,10,8]),side=42,
             metrics=dict(doors=[dict(a='x',b=a,segment=[[x,1.6],[x,3.6]]) for a,x in [('y',10),('z',27)]]
                          +[dict(a='z',b=None,id='main',segment=[[37,2],[37,4]])],
                          fill=1,compact=.4,parts=1,enclosed=0))
    change=shift(d,rec)
    assert change['before']['fit']==0 and change['after']['fit']==1
    assert change['after']['reachable']==3 and rec['boxes']==change['plan']['boxes']
