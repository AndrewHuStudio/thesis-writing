from layout_engine.role_access_audit import role_errors
def test_real_anchor_role_and_window_are_verified_without_inventing_passage():
    c=dict(entrances={"publicA":{"role":"patient"},"sideB":{"role":"patient","groups":["ENT"]},"staffC":{"role":"staff"}},
           groups={"ENT":["exam"]},destination_obligations={
           "exam":dict(roles=["patient","staff"],anchor_ids={"patient":["publicA","sideB"],"staff":["staffC"]},patient_service_window=False),
           "counter":dict(roles=["staff"],anchor_ids={"staff":["staffC"]},patient_service_window=True)})
    g=dict(relations=[dict(type="interface",b="@"+k,entrance_role=v["role"])for k,v in c["entrances"].items()])
    plan=dict(doors=[dict(id="w",a="waiting",b="counter",kind="window",roles=["patient"])])
    check=dict(verified=["w"],levels={"patient@publicA":{"exam":2,"waiting":1},"patient@sideB":{"exam":2},"staff@staffC":{"exam":2,"counter":1}})
    assert role_errors(dict(source_contract=c),g,plan,check)==[]
    check["levels"]["patient@publicA"]["counter"]=4
    assert "patient access to controlled destination counter" in role_errors(dict(source_contract=c),g,plan,check)
    del check["levels"]["patient@sideB"]["exam"]
    assert "dedicated entry sideB cannot reach exam" in role_errors(dict(source_contract=c),g,plan,check)
