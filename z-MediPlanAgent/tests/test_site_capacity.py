from layout_engine.site_capacity import solve_capacity,shape_variants
from layout_engine.capacity_refinement import guide_from_capacity
from layout_engine.port_compatibility import compatibility
from layout_engine.capacity_refinement import refine


def edge(i,a,b):return dict(id=i,a=a,b=b,type='door',level='must',width=1.1,roles=['staff'])

def sample():
    poly=dict(exterior=[[0,0],[24,0],[24,20],[0,20]])
    p=dict(gross=[10,180],layout_site=dict(units='m',boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)],entrance_anchors=[dict(id='main',point=[0,10])]))
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='pod'),'B':dict(group='pod')},relations=[edge('h','H','A'),edge('in','A','B'),edge('gate','H','@main')|dict(type='interface',face='W')])
    opt=dict(unit='pod',graph=dict(relations=[edge('h','A','@H')|dict(type='interface')]),ports={'h':'W'},result=dict(status='verified',plan=dict(boxes={'A':[0,0,3,3],'B':[3,0,6,3]})))
    spec=dict(area=10,short=2,cap=30)
    return p,g,{'H':spec,'A':spec,'B':spec},{'pod':[opt]}


def test_capacity_all_units_contact_and_gate_ray():
    p,g,sizes,pool=sample();q=solve_capacity(p,g,sizes,pool,4,budget=.5,seed=4)
    assert q['status']in ('FEASIBLE_CONSTRUCTIVE','OPTIMAL','FEASIBLE'),q['status']
    assert set(q['assigned'])=={'H','pod'}
    a,b=map(lambda v:set(map(tuple,v)),q['assigned'].values());assert not a&b
    assert all(v['contact_m']>=v['required_m']for v in q['interface_witness'])
    assert set(map(tuple,q['gate_witness']['gate']['clear_ray'])).isdisjoint(a|b)
    h,w,detail=guide_from_capacity(p,g,sizes,pool,q);assert set(h)=={'H','pod'}


def test_capacity_guidance_can_refine_to_all_real_rooms():
    p,g,sizes,pool=sample();c=compatibility(p,g,sizes,pool)
    q=refine(p,g,sizes,pool,c,4,budget=1.4,seed=4);assert q['status']=='OPTIMAL',q['status']
    assert set(q['boxes'])=={'H','A','B'}
    assert abs(q['gates']['gate'][0]-10)<=4+1e-7

def test_same_receiver_does_not_make_independent_components_rigid():
    from layout_engine.partitioned_floor import region_contract
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='one'),'B':dict(group='two')},relations=[edge('a','H','A'),edge('b','H','B')]);regions=region_contract(g,{'one':['A'],'two':['B']},merge_shared_receivers=False)['regions']
    assert len(regions)==2 and {tuple(r['units'])for r in regions}=={('one',),('two',)}


def test_receiver_length_uses_distance_between_door_intervals_not_width_sum():
    from layout_engine.site_capacity import receiver_spans
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='pod'),'B':dict(group='pod')})
    opt=dict(unit='pod',graph=dict(relations=[edge('a','A','@H')|dict(type='interface'),edge('b','B','@H')|dict(type='interface')]),ports={'a':'W','b':'W'},result=dict(status='verified',plan=dict(boxes={'A':[0,0,4,4],'B':[0,18,4,22]})))
    z=receiver_spans(g,{'pod':[opt]})[('H','pod')];assert z['span_m']>17 and z['span_m']<19
