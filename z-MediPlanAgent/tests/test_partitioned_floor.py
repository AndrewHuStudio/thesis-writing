from layout_engine.partitioned_floor import region_contract, collisions, assemble


def edge(i,a,b):
    return dict(id=i,a=a,b=b,type='door',level='must',width=1.1,roles=['staff'])


def test_region_partition_keeps_required_cross_unit_contact():
    g=dict(nodes={k:dict(group=u) for k,u in {'H':'public','J':'public','A':'one','B':'two','C':'three'}.items()},
           relations=[edge('1','H','A'),edge('2','A','B'),edge('3','J','B'),edge('4','J','C')])
    r=region_contract(g,{'one':['A'],'two':['B'],'three':['C']})
    assert r['skeleton']==['H','J']
    assert any(x['units']==['one','two'] and x['receivers']==['H','J'] for x in r['regions'])
    assert sorted(k for x in r['regions'] for k in x['members'])==['A','B','C']


def test_collision_uses_actual_cells_not_empty_envelope():
    a=dict(boxes={'A':[0,0,2,1],'B':[0,1,1,3]});b=dict(boxes={'C':[1,1,2,3]})
    assert collisions([a,b],[{'A','B'},{'C'}])==[]
    b['boxes']['C']=[.5,1,2,3]
    assert collisions([a,b],[{'A','B'},{'C'}])[0]['rooms']==[('B','C')]


def test_actual_partition_macro_and_full_acceptance_original_links():
    from layout_engine.fit_detail import cuts
    poly=dict(exterior=[[0,0],[21,0],[21,18],[0,18]])
    p=dict(gross=[20,180],layout_site=dict(units='m',boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='pod'),'B':dict(group='pod')},relations=[edge('h','H','A'),edge('in','A','B')])
    opt=dict(unit='pod',graph=dict(relations=[edge('h','A','@H')|dict(type='interface')]),ports={'h':'W'},result=dict(status='verified',plan=dict(boxes={'A':[0,0,3,3],'B':[3,0,6,3]})))
    spec=dict(area=10,short=2,cap=20)
    q=assemble(p,g,{'H':spec,'A':spec,'B':spec},{'pod':['A','B']},{'pod':[opt]}, {},{},lambda m,r:None,seed=1,budget=1,skeleton_budget=1)
    assert q['status']=='OPTIMAL',q
    assert set(q['boxes'])=={'H','A','B'}
    assert {x['id'] for x in cuts(g,q)}=={'h','in'}
    assert q['partition']['contract']['macro_probe']=='region/1'

def test_independent_regional_portfolio_is_rechecked_in_original_world():
    from layout_engine.regional_portfolio import solve_portfolios
    from layout_engine.fit_detail import cuts
    poly=dict(exterior=[[0,0],[21,0],[21,18],[0,18]])
    p=dict(gross=[20,180],layout_site=dict(units='m',boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='pod'),'B':dict(group='pod')},relations=[edge('h','H','A'),edge('in','A','B')])
    opt=dict(unit='pod',graph=dict(relations=[edge('h','A','@H')|dict(type='interface')]),ports={'h':'W'},result=dict(status='verified',plan=dict(boxes={'A':[0,0,3,3],'B':[3,0,6,3]})))
    spec=dict(area=10,short=2,cap=20)
    q=solve_portfolios(p,g,{'H':spec,'A':spec,'B':spec},{'pod':['A','B']},{'pod':[opt]}, {},{},lambda m,r:None,seed=1,budget=2,skeleton_budget=1)
    assert q['status']=='OPTIMAL',q
    assert set(q['boxes'])=={'H','A','B'}
    assert {x['id']for x in cuts(g,q)}=={'h','in'}
    assert q['partition']['verified_regions']==1
    assert 'H' not in q['partition']['local'][0]['offer']['result']['plan']['boxes']

def test_compaction_merges_only_actual_union_and_preserves_concavity():
    from layout_engine.coordination_graph import merged_cell_sets
    assert sorted(map(tuple,merged_cell_sets({'a':[0,0,3,1],'b':[0,1,1,3]})))==[('a',),('b',)]
    assert merged_cell_sets({'a':[0,0,3,1],'b':[0,1,3,3]})==[['a','b']]

def test_port_domains_prune_only_incompatible_actual_face_width():
    from layout_engine.port_compatibility import compatibility
    g=dict(nodes={'H':dict(group='public'),'A':dict(group='pod')},relations=[edge('h','H','A')])
    opt=dict(unit='pod',graph=dict(relations=[edge('h','A','@H')|dict(type='interface')]),ports={'h':'W'},result=dict(status='verified',plan=dict(boxes={'A':[0,0,3,3]})))
    spec=dict(area=10,short=2,cap=20)
    c=compatibility({},g,{'H':spec,'A':spec},{'pod':[opt]});assert c['zero_edges']==[] and c['domains']=={'pod':list(range(8))}
    g['relations'][0]['width']=3.2
    c=compatibility({},g,{'H':spec,'A':spec},{'pod':[opt]});assert c['zero_edges']==['h'] and c['empty_domains']==['pod']
