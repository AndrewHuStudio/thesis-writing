"""02H-E offline assertions. Check the archived constructions without spending more proposal slots."""
from copy import deepcopy
from math import dist
from itertools import pairwise

import pytest
from shapely import box, LineString
from shapely.geometry import shape, mapping

pytest.importorskip('ortools')
from experiments.layout02hb_check import independent
from experiments.layout02he_run import ACCEPTANCE, H4, ARCHIVE, Program, read, choose, fingerprint
from experiments.layout02he_zones import sections, boundaries, allocate, schedules
from experiments.layout02he_geometry import budget, recover, construct
from experiments.layout02he_edge import reconcile
from experiments.layout02he_scale import solve_slots
from experiments.layout02he_travel import stand_path
from experiments.layout02he_transfer import assess


@pytest.fixture(scope='module')
def root():
    root = ACCEPTANCE/'layout02h-e-20261214'
    if not (root/'aligned/selection.json').exists():
        pytest.skip('02H-E evidence is local')
    return root


def test_no_invented_spine_for_offset_courts():
    from shapely import union_all
    mask = dict(shell=mapping(box(0,0,80,50)),cores=[],
                court=mapping(union_all([box(50,8,60,12),box(50,25,60,32)])))
    with pytest.raises(ValueError,match='flank'):
        sections(mask)


def test_disconnected_capacity_excludes_island():
    from shapely import union_all
    mask = dict(floor=mapping(union_all([box(0,0,3000,2000),box(0,3000,6000,4000)])))
    site = dict(opening=[0,6000,0],gap=[3000],landing=[1000,5000],height=4000,width=6000)
    cut, = [c for c in boundaries(mask,site,100) if c['x']==3000]
    assert cut['area']==[9,3] and cut['continuous']==[6,3]


def test_intact_groups_and_infeasible_slot():
    slots = [(0,'upper'),(1,'lower')]
    profiles = {'a':{'upper':5,'lower':4},'b':{'upper':6,'lower':7}}
    preferred = {'a':0,'b':1}
    assert solve_slots(profiles,[6,6],slots,preferred)['order']==['b','a']
    assert solve_slots(profiles,[5,6],slots,preferred) is None
    assert solve_slots({'a':{'upper':5},'b':{'upper':2}},[10,10],slots,preferred) is None


def test_seat_to_door_needs_a_physically_clear_route():
    floor = box(0,0,9,6)
    door = [(8,6),(6,6)]
    for obstacle,reachable in [(box(3,0,5,4),True),(box(3,0,5,5),False)]:
        free = floor-obstacle
        path = stand_path(free,free.buffer(-.602,quad_segs=16),(1,1),door)
        assert bool(path)==reachable
        if path:
            assert path[-1]==(7,6)
            assert LineString(path).distance(obstacle)>=.6-1e-7


def test_fail_closed_on_empty_allocation():
    assert construct(None,None,{'selected':None},None)[2]=='no eligible partition'


def test_corner_turn_keeps_shared_walls_and_rejects_wrong_section():
    from types import SimpleNamespace
    from shapely import union_all
    from experiments.layout02he_geometry import turn
    g = SimpleNamespace(gate='gate',branch='branch')
    p = SimpleNamespace(a={'one':12_000_000,'two':16_000_000,'three':16_000_000})
    wing = dict(outer_start=1000,head=5500,cap=5500,inner=9000)
    fold = dict(width=4000,end=11000,reach=8000,tail=7000,stop=8000,
                col=['one','two'],row=['three'])
    cells = {}
    turn(cells,p,wing,fold,g)
    assert set(cells)=={'gate','branch','one','two','three'}
    assert sum(v.area for v in cells.values())==union_all(list(cells.values())).area
    for key in ['two','three','gate']:
        assert (cells[key].boundary & cells[g.branch].boundary).length>=1200
    with pytest.raises(AssertionError):
        turn({},p,wing,dict(fold,reach=7500),g)


def test_verified_readback_and_missing_time_are_explicit(root):
    import csv
    with (root/'comparison.csv').open(encoding='utf-8-sig') as f:
        candidates = {v['candidate']:v for v in csv.DictReader(f)}
    assert len(candidates)==13 and candidates['B2']['issue']=='no eligible partition'
    assert not candidates['B2']['edge_and_review_s'] and not candidates['B2']['passed']
    if read(root/'B3/evaluation.json').get('resumed'):
        assert not candidates['B3']['build_s'] and float(candidates['B3']['use_s'])>0
    assert candidates['C6']['hall_disc_mm']==candidates['A1']['hall_disc_mm']=='1350'
    assert candidates['C6']['layout_sha256']==candidates['B6']['layout_sha256']
    assert candidates['C3']['layout_sha256']!=candidates['B3']['layout_sha256']


def test_programmatic_assignment_recovers_service_failure(root):
    p = Program(read(root/'inputs63.json'))
    m = read(root/'C2/mask.json')
    a = read(root/'analysis63.json')['analysis']
    job = schedules()[1]
    b = allocate(p,m,a,job,a['partition']['assignment'])
    assert not b['selected'] and b['partitions'][0]['stop']=='service strip'
    c = allocate(p,m,a,job)
    assert len(c['partitions'])==2**len(p.groups)
    assert sorted(c['selected']['assignment'].values())==[0,0,0,1,1]
    assert c['selected']['assignment']==read(root/'C2/zones.json')['selected']['assignment']
    assert len(c['cuts'])==5 and c['selected']['cut']['x'] in [x['x'] for x in c['cuts']]


def test_assignment_constrains_geometry_and_has_a_closed_budget(root):
    p = Program(read(root/'inputs63.json'))
    folder = root/'aligned/C6'
    m = read(folder/'mask.json')
    cells = recover(read(folder/'floor_layout.json'),m)
    alloc = read(root/'C6/zones.json')
    selected = alloc['selected']
    ledger = budget(p,m,selected,cells)
    assert not ledger['errors'] and ledger==read(folder/'budget.json')
    assert sum(z['occupied_m2']+z['remaining_m2'] for z in ledger['zones'])==pytest.approx(
        shape(m['floor']).area/1e6)
    for zone in ledger['zones']:
        assert sum(zone['components_m2'].values())==pytest.approx(zone['occupied_m2'])
        assert all(zone['components_m2'][k]>0 for k in ['waiting','branch','work','main','entry'])
    bad = deepcopy(selected)
    g = p.groups[0]
    bad['assignment'][g.branch] ^= 1
    errors = budget(p,m,bad,cells)['errors']
    assert g.gate in errors and g.branch in errors
    with pytest.raises(ValueError,match='instance'):
        budget(p,m,selected,{k:v for k,v in cells.items() if k!=g.gate})


def test_edge_repair_preserves_every_other_instance_and_all_openings(root):
    p = Program(read(root/'inputs63.json'))
    raw = read(root/'evaluation.json')
    result = read(root/'aligned/evaluation.json')
    assert len(result)==len(raw)==13
    for name,job in read(root/'schedule.json')['tasks']:
        if name=='B2':
            assert raw[name]['hard'] and result[name]['excluded']
            continue
        m = read(root/name/'mask.json')
        old = read(root/name/'floor_layout.json')
        new = read(root/'aligned'/name/'floor_layout.json')
        assert old['openings']==new['openings'] and len(new['openings'])==74
        cells = recover(old,m)
        updated,strips = reconcile(cells,p,read(root/name/'zones.json'),job)
        back = recover(new,m)
        assert all(g.equals(back[k]) for k,g in updated.items())
        assert [k for k,v in cells.items() if not v.equals(back[k])]==[p.main]
        assert all(s['added_m2']>0 for s in strips)
        assert raw[name]['excluded']==['continuity'] and not result[name]['excluded']
        assert not independent(new,m,p.inp)['issues']


@pytest.mark.parametrize('mode,winners',[('aligned','B6C6'),('shell','B3C3')])
def test_controls_and_ranking(root,mode,winners):
    data = read(root/mode/'evaluation.json')
    assert len({(v['input_hash'],v['mask_hash']) for v in data.values()})==1
    if mode=='aligned':
        assert data['B6']['hash']==data['C6']['hash']
    for name,row in data.items():
        if name=='B2':
            continue
        assert not row['hard'] and not row['wait_block']
        assert [row[k] for k in ['n','access','separate','routes','targets','target_pairs']]==[63,71,4,67,53,117]
        assert row['passed']==row['tested']==43 and row['seats']==51
        assert sorted(h['seats'] for h in row['halls'].values())==[10,10,10,10,11]
    selected = []
    for arm in 'BC':
        subset = [v for k,v in data.items() if k.startswith(arm)]
        assert len(subset)==len(schedules())==6
        selected.append(choose(subset,data['A1'])['selected'])
    assert ''.join(selected)==winners
    bad = deepcopy(data['C6'])
    bad.update(traffic=0,hard=['blocked route'])
    assert choose([bad],data['A1'])['selected'] is None


def test_h5_endpoints_and_chair_obstacles(root):
    legs = read(root/'H5/evaluation.json')
    assert len(legs)==42
    for trip in legs.values():
        assert trip['full_m']==pytest.approx(trip['endpoint_m']+trip['outdoor_m']+trip['door_to_door_m'])
    for tag,count in [('H5-A1',72),('H5-C4',78)]:
        paths = read(root/f'H5/{tag}-seats.json')
        assert len(paths)==count
        for item in paths:
            assert item['path'] and sum(dist(x,y) for x,y in pairwise(item['path']))==pytest.approx(item['metres'])
            assert all(LineString(item['path']).distance(box(*s['bounds']))>=.6-1e-7
                       for s in paths if s['hall']==item['hall'])


@pytest.mark.parametrize('n',[23,63,154])
def test_frozen_archives_and_topology(root,n):
    old = ARCHIVE/H4[n]
    now = root/'regression'/H4[n]
    assert read(root/'regression'/f'inputs{n}.json')==read(ARCHIVE/f'inputs{n}.json')
    for name in ('floor_layout','routes','usage','review'):
        assert read(now/f'{name}.json')==read(old/f'{name}.json')
    if n==154:
        q = read(root/'large/decision.json')['review']
        assert not q['excluded'] and q['hash']!=fingerprint(read(old/'floor_layout.json'))
        assert q['passed']==q['tested']==104 and q['seats']==120 and q['routes']==202
        assert not read(root/'large/budget.json')['errors']


def test_held_out_area_failure_and_scale_ambiguity(root):
    record = read(root/'transfer71.json')
    tasks = {n:Program(read(root/f'inputs{n}.json')) for n in (63,154)}
    for old in record['checks']:
        result = assess(record['observation'],old['scale_px'],tasks)
        assert result['hash']==old['hash'] and result['available_m2']<.99*4010
        assert any('flank' in s for s in result['limits'][63]['stops'])
    assert record['checks'][2]['minimum_span_m']<51<record['checks'][1]['minimum_span_m']
