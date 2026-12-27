"""No hospital files, original project databases or external model."""
from copy import deepcopy
from unittest.mock import Mock, patch
import pytest

from agents.brief_design import Night
from core.tools import ToolError
from tools.demand13 import assess, verified
from tools.planning_balance import ledger
from layout_engine.reservation_proof import InterfaceProof, annotate


def project():
    c = dict(beds=0, total_m2=300, floor_m2=[50, 80])
    room = dict(service="GP", activity="A", area=20, range_m2=[18,22], places=1, short=3.1, kind="consultation")
    rooms = {"a":room, "b":deepcopy(room)}
    plan = dict(basis="hypothesis", without_consult=1, day=dict(floor_unique=10,hour_share=.5),
                demand=[dict(activity="A", first=4, returns=1, per_room_hour=5, minutes=12, utilization=.5)])
    brief = dict(peak_hour=5, escorts=0, dwell_minutes=6, lobby=15, occupants=1, room_net=40,
                 consultation=assess(5,rooms,plan))
    return dict(commission09=c, rooms=rooms, gross=c["floor_m2"], brief=brief)


def test_own_contacts_and_soft_ranges():
    p=project()
    q=ledger(p)
    assert q["by_activity"]["A"]["required"]==2
    assert q["by_activity"]["A"]["rooms_if_one_extra_contact"]==3
    assert q["area"]["free_after_lobby"]==[29,25,21]
    p["brief"]["lobby"]=50
    assert ledger(p)["area"]["free_after_lobby"][1]<0
    p["brief"]["balance"]=ledger(p)
    verified({"problem":p})
    p["rooms"]["a"]["range_m2"][1]=23
    with pytest.raises(ToolError,match="来源"):verified({"problem":p})


@pytest.mark.parametrize("invalid",["minutes","day","lobby","gross","net","basis"])
def test_balance_discrepancies(invalid):
    p=project()
    b=p["brief"]
    a=b["consultation"]["assumptions"]
    if invalid=="minutes":a["demand"][0]["minutes"]=15
    if invalid=="day":a["day"]["hour_share"]=.51
    if invalid=="lobby":b["occupants"]=3
    if invalid=="net":b["room_net"]=20
    if invalid=="gross":p["gross"][1]=p["gross"][0]=18
    if invalid=="basis":a["basis"]=" "
    with pytest.raises(ToolError):ledger(p)


def test_specialists_do_not_close_parent_scope():
    obj=object.__new__(Night)
    items={"finish":object(),"delegate":object()}
    rows=[dict(agent="topology",task_id="child",tool="publish",receipt={"ok":False})for _ in range(3)]
    parent=dict(agent="lead",task_id="parent",evidence=rows)
    obj.store=Mock()
    with patch("agents.coop_design.Joint.scoped_tools",return_value=items):
        assert "delegate" in obj.scoped_tools(parent,items)
        assert "delegate" not in obj.scoped_tools(dict(agent="topology",task_id="child",evidence=rows),items)
        assert "delegate" in obj.scoped_tools(dict(agent="topology",task_id="other",evidence=rows),items)


def test_hidden_delegate_cannot_create_child():
    obj=object.__new__(Night)
    obj.registry=Mock(return_value={"delegate":Mock()})
    obj.agents={"lead":Mock()}
    obj.scoped_tools=Mock(return_value={"finish":Mock()})
    obj.execute=Mock(return_value="denied")
    state={"agent":"lead"}
    with patch("agents.coop_design.Joint.handoff")as hand:
        fn=obj.handoff(Mock(name="delegate"),Mock())
        assert fn(state)=="denied"
        hand.return_value.assert_not_called()
        obj.execute.assert_called_once_with(state,obj.scoped_tools.return_value)


def test_order_proof_independent_of_dimensions():
    x=object.__new__(InterfaceProof)
    x.points={}; x.nodes=["a","b"]; x.directions={}
    x.edges={"door":dict(a="a",b="b",type="open")}
    x.orders={"x":("a","b",0),"y":("a","b",1)}
    x.spec={};x.caps={};x.outdoors={}
    assert x.check(["door","x","y"],False,.1)[0]=="INFEASIBLE"
    for pair in [["door","x"],["door","y"],["x","y"]]:
        assert x.check(pair,False,.1)[0]=="OPTIMAL"


def test_unknown_by_itself_is_not_a_proof():
    src={"coarse":{"status":"UNKNOWN"}}
    annotate({},src,1,"sample")
    assert "feedback" not in src
