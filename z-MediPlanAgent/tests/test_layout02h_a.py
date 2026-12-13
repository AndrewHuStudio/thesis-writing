"""Offline H5 regression. The full formal snapshot stays in the local evidence area."""
from copy import deepcopy

import pytest
from shapely import Polygon, union_all
from shapely.affinity import affine_transform
from shapely.geometry import mapping

pytest.importorskip("ortools")
from experiments.layout02h_sources import records
from experiments.layout02h_boundary import mask,read,line_support
from experiments.layout02h_base import place,baseline,SOURCES
from experiments.layout02h_banks import construct
from experiments.layout02h_review import check_geometry,local,fit_rooms


def fixture_geometry():
    return mask(dict(**records()['H5'],source='H5.png'),33.55)


def test_boundary_gaps_are_reported():
    import numpy as np
    gray=np.full((40,40),255,dtype=np.uint8)
    square=[(1,1),(31,1),(31,31),(1,31)]
    gray[1,1:32]=0
    support=line_support(gray,square)
    assert support['samples']==120 and support['linf_2px']<0.3
    assert support['unsupported_runs_10px'][0]['samples']==85


def test_drawings_and_disjoint_courts():
    rows=records()
    assert [len(r['courts']) for r in rows.values()]==[0,4,1,2,1]
    for r in rows.values():
        p=Polygon(r['outer'],r['courts'])
        assert p.is_valid and p.area>0
        assert not r['entries'] or r is rows['H4']
    shell,court,cores,floor=fixture_geometry()
    assert len(cores)==4 and floor.area==410843881
    assert (floor & union_all([court,*cores])).area==0
    assert shell.area==floor.area+court.area+sum(c.area for c in cores)


@pytest.fixture
def brief():
    source=SOURCES[17]/'inputs.json'
    if not source.is_file():
        pytest.skip("Archived formal17 fixture not installed")
    return read(source)


def test_locked_straight_family_is_infeasible(brief):
    shell,_,_,floor=fixture_geometry()
    layout,rec=baseline(brief,affine_transform(floor,place(shell)))
    assert layout is None and rec['status']=='infeasible'
    assert rec['free_cells']==1552


def test_construction_keeps_access_and_detects_corruption(brief,tmp_path):
    before=deepcopy(brief)
    shell,court,cores,floor=fixture_geometry()
    matrix=place(shell)
    m=dict(shell=mapping(shell),court=mapping(court),cores=list(map(mapping,cores)),
           floor=mapping(floor),to_site_mm=matrix)
    layout,rec=construct(brief,shell,court,cores,floor,matrix,tmp_path)
    assert brief==before and not rec['missing']
    check=check_geometry(layout,m,brief)
    assert len(check['doors'])==23 and check['issues']==[]
    assert check['in_court']==check['in_cores']==check['outer']==check['overlap']==0
    assert rec['portal_changes'][0][0]=='opening_003'
    kinds={s['id']:s['semantics']['type'] for s in brief['spatial_topology']['instances']}
    _,fits=fit_rooms(local(layout,m),kinds,False)
    assert len(fits)==3 and all(fits.values())
    damaged=deepcopy(layout)
    d=damaged['openings'][0]
    d['segment']=[[1,1],[2.2,1]]
    assert d['id'] in check_geometry(damaged,m,brief)['issues']
    damaged['openings'].pop(0)
    assert 'relations' in check_geometry(damaged,m,brief)['issues']
    damaged['spaces'][0]['polygon']=damaged['spaces'][1]['polygon']
    assert 'overlap' in check_geometry(damaged,m,brief)['issues']
    damaged=deepcopy(layout)
    damaged['spaces'][0]['polygon']['exterior']=[[13,15],[14,15],[14,16],[13,16]]
    intrusion=check_geometry(damaged,m,brief)
    assert 'mask' in intrusion['issues'] and intrusion['in_court']==1


def test_no_fallback_if_floor_reduced(brief,tmp_path):
    shell,court,cores,floor=fixture_geometry()
    layout,rec=construct(brief,shell,court,cores,floor.buffer(-100,join_style='mitre'),place(shell),tmp_path)
    assert layout is None and rec['status']=='no_candidate'
    assert len(read(tmp_path/'search.json'))==160
