from layout_engine.conflict_neighborhood import focus_units,expand_portfolio

def test_core_expands_actual_incident_groups_not_unrelated_ones():
    g=dict(nodes={"a":dict(group="podA"),"b":dict(group="podB"),"c":dict(group="podC"),"d":dict(group="podD"),"e":dict(group="podE"),"hall":dict(group="public")},
           relations=[dict(a="a",b="hall"),dict(a="b",b="hall"),dict(a="b",b="c"),dict(a="d",b="e")])
    assert focus_units(g,[dict(a="hall",b="b")],{"podA","podB","podC","podD","podE"},limit=3)==["podB","podA","podC"]
    assert focus_units(g,[],{"podA","podB"})==[]

def test_expand_retains_existing_candidate_and_prefers_different_pose():
    def offer(width,face):
        return dict(result=dict(plan=dict(boxes={"x":[0,0,width,3]})),ports={"a":face})
    options=[offer(3,"W"),offer(3,"W"),offer(4,"W"),offer(3,"N")]
    assert expand_portfolio(options,[0],[0,1,2,3],limit=3)==[0,2,3]

def test_actual_cp_core_guides_shape_choice_with_all_required_doors():
    from layout_engine.coordination_graph import coordinate
    from layout_engine.fit_detail import cuts
    poly=dict(exterior=[[0,0],[15,0],[15,8],[0,8]])
    p=dict(gross=[20,47],layout_site=dict(units="m",boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    def e(i,a,b):return dict(id=i,a=a,b=b,type="door",level="must",width=1.1,roles=["staff"])
    g=dict(nodes={k:dict(group="pod"if k in "AB"else "back")for k in "LABR"},relations=[e("w","L","A"),e("inside","A","B"),e("e","B","R")])
    def offer(width):
        ports=dict(w="W",e="E")
        graph=dict(relations=[e("w","A","@L")|dict(type="interface"),e("e","B","@R")|dict(type="interface")])
        return dict(unit="pod",graph=graph,ports=ports,result=dict(status="verified",plan=dict(boxes={"A":[0,0,width/2,3],"B":[width/2,0,width,3]})))
    all_options=[offer(5.2),offer(6)]
    sizes={k:dict(area=8,short=2,cap=13)for k in "LR"}
    def run(ids):
        return coordinate(p,g,sizes,{"pod":[all_options[i]for i in ids]},budget=.3,seed=1,exact=True,
                          diagnose_contacts=True,retain=dict(L=[10,10,40,50],R=[100,10,130,50]),
                          footprint=("assembly",None,{}))
    q=run([0]);assert q["status"]=="INFEASIBLE"
    focus=focus_units(g,q["assumption_diagnostic"]["core"],{"pod"})
    assert focus==["pod"]
    ids=expand_portfolio(all_options,[0],[0,1],limit=2)
    q=run(ids);assert q["status"]=="OPTIMAL" and ids[q["chosen"]["pod"]]==1
    assert {d["id"]for d in cuts(g,q)}=={"w","inside","e"}
