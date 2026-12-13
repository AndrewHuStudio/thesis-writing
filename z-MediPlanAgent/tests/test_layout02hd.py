"""Independent checks of policy, geometry witnesses, adverse comparisons and archived controls."""
from copy import deepcopy

import pytest
from shapely import box

pytest.importorskip('ortools')
from experiments.layout02hd_analysis import analyse, partition
from experiments.layout02hd_banks import spans
from experiments.layout02hd_generate import actions, construct, revise
from experiments.layout02hd_run import ARCHIVE, H4, Program, read, make_wing
from experiments.layout02hd_quality import dominates, loss, choose, movement
from experiments.layout02hb_check import independent, audit_layout, checked, SOURCES
from experiments.layout02e_use import network_use


def source(n,ref):
    if not (ARCHIVE/ref/'mask.json').exists():
        pytest.skip('needs the offline 02H-C evidence')
    return read(ARCHIVE/f'inputs{n}.json'),read(ARCHIVE/ref/'mask.json')


def test_whole_region_capacity_infeasible_and_balanced():
    assert partition({'a':50,'b':50},[99,1])['status']=='INFEASIBLE'
    split = partition({'a':50,'b':20,'c':30},[60,60])
    assert split['loads_dm2']==[50,50]
    assert split['assignment']['b']==split['assignment']['c']!=split['assignment']['a']


def test_project_entire_depth_including_corner_obstacle():
    core = box(2500,9000,3700,10000)
    shell = box(0,0,8000,12000)
    assert spans(shell,[core],0,9100)==[[0,2500],[3700,8000]]
    assert spans(shell,[core],0,8900)==[[0,8000]]


def test_depth_is_derived_and_failure_is_bounded():
    from shapely.affinity import translate
    from experiments.layout02hd_banks import fit_banks, in_frame
    inp,m = source(23,'H1-pair')
    p = Program(inp)
    shell = in_frame(m,m['shell'])
    def fit(offset):
        cores = [translate(in_frame(m,c),offset) for c in m['cores']]
        return fit_banks(p,p.groups,shell,cores,5459,21627,1350)
    assert fit(0)[0]==14800
    assert fit(150)[0]==14600
    assert fit(-50) is None


@pytest.mark.parametrize('n',list(H4))
def test_partition_is_proposal_only(n):
    i,m = source(n,H4[n])
    a = analyse(i,m)
    assert len(a['through'])=={23:2,63:5,154:10}[n]
    assert set(a['partition']['assignment'])==set(a['through'])
    assert a['partition_only'] and not actions(a)


def test_same_graph_different_boundary_different_policy():
    i,m = source(23,'H1-pair')
    _,other = source(23,H4[23])
    data = analyse(i,m)
    assert data['eligible']==['dual','wings','mixed']
    assert not analyse(i,other)['eligible']
    for s in i['spatial_topology']['instances']:
        s['name']='x'
    assert analyse(i,m)==data
    m['to_site_mm'][4]+=1000000
    assert not analyse(i,m)['eligible']


def test_budget_and_feedback():
    i,m = source(17,'H5-aligned')
    data = analyse(i,m)
    assert len(data['entrances'])==1
    assert any(len(g['ports'])>=2 and g['priority'] for g in data['groups'])
    with pytest.raises(ValueError):
        actions(data,'dual')
    jobs = actions(data)
    assert len(jobs)==len(actions(data,'court'))==6
    history = [{'blocked':['x']},{'seats':21},{'seats':22}]
    assert revise(jobs,3,history,False)[0]['scale']>jobs[3]['scale']
    history[0]['blocked'] = []
    assert revise(jobs,3,history,False)[0]==jobs[3]


@pytest.mark.parametrize('idx',[0,1,2])
def test_rotate_mirror_and_open_full_segments(idx):
    inp,m = source(23,'H1-pair')
    snapshot = deepcopy(inp)
    data = analyse(inp,m)
    layout,meta = construct(Program(inp),m,data,actions(data)[idx])
    assert not independent(layout,m,inp)['issues']
    assert len(meta['sections']['free_spans'])==2
    assert len([o for o in layout['openings'] if o['to_id'] is None])==2
    assert inp==snapshot
    # Deleting any one approved door must still fail.
    layout['openings'].pop(0)
    assert 'relations' in independent(layout,m,inp)['issues']


@pytest.mark.parametrize('idx,blocked',[(0,True),(1,False)])
def test_court_route_and_transfer(idx,blocked):
    inp,m = source(17,'H5-aligned')
    data = analyse(inp,m)
    layout,meta = construct(make_wing(inp,m),m,data,actions(data)[idx])
    assert not independent(layout,m,inp)['issues']
    assert meta['transfer']['brief:registration:1'][0]!=meta['transfer']['brief:registration:1'][1]
    with checked(SOURCES[17]) as (store,frozen):
        assert frozen==inp
        audit = audit_layout(store,layout)
        net = network_use(layout,audit)
        assert bool(net['blocked'])==blocked
        if not blocked:
            legs,means,cross = movement(audit,net)
            assert len(legs)==21 and means['patient']<11.94
            assert cross['patient+staff']['contact']
            assert 'soiled_material' not in means


def test_pareto_does_not_cancel_a_loss_or_impute_missing_flow():
    assert not dominates(dict(a=1,b=9),dict(a=2,b=8))
    assert dominates(dict(a=1,b=8),dict(a=2,b=8))
    with pytest.raises(ValueError):
        dominates(dict(a=1),dict(a=1,b=2))


def test_hard_stop_and_seat_protection():
    assert choose([dict(hard=['door'],seats=800)],{})['selected'] is None
    row = dict(failed=[],tested=2,paired=0,hard=[],groups=1,backbone=1,wait_block=0,
               halls={'hall':dict(seats=20,combined=30,clear=1400)})
    bad = deepcopy(row)
    bad['halls']['hall'].update(seats=23,clear=1200)
    assert loss(bad,row)==['clear hall']
    bad['wait_block']=1
    assert 'blocked after seating' in loss(bad,row)


def test_seat_estimate_substitutes_only_endpoint_lengths():
    from experiments.layout02hd_verify import seat_sensitivity
    leg = dict(kind='patient',length=25,route=['x','y','z'])
    part = dict(space_id='x',from_opening_id=None,to_opening_id='a',length_m=8)
    through = dict(space_id='y',from_opening_id='a',to_opening_id='b',length_m=12)
    flows = [dict(route=leg['route'],parts=[part,through])]
    assert seat_sensitivity([leg],flows,{'x':{},'y':{}}) is None
    halls = {'x':dict(empty_hall_from_stands={'a':6}),'y':{}}
    assert seat_sensitivity([leg],flows,halls)==23


def test_same_flow_id_cannot_hide_a_change_in_instance_route():
    from experiments.layout02hd_verify import compare_legs
    row = dict(kind='patient',flow='first',route=['a','b'],length=10,outdoor=3,through=5,caps=2)
    with pytest.raises(AssertionError):
        compare_legs([row],[dict(row,route=['a','c'])])
    result, = compare_legs([row],[dict(row,length=8,caps=0)])
    assert result['room']==-2 and result['through']==0
