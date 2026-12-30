from copy import deepcopy
from functools import partial
import json

import pytest

from core.artifacts import validate_value
from core.store import Store
from experiments.autonomy_small.formal import check_copy
from experiments.autonomy_small.closure import SHARING
from experiments.campus.schedule import request
from layout_engine.validation import fingerprint
from tools.campus import expand, publish, view
from tools.group_brief import ALL, PROJECT, BRIEF, ORG
from tools.group_design import ARTIFACTS


def capacity():
    return dict(project_revision=1, expected_revision=0, peak_hour=32, dwell_minutes=14,
                escorts=0.6, per_person=1.9, sharing=SHARING,
                adjust=[dict(unit="B", name="综合候诊", area=34, count=1, places=16)],
                decision=json.dumps(dict(project=1, brief=1, basis="规划假设", capacity=[32, 14, 0.6, 1.9],
                                         changes=[["B", "综合候诊", "席位需求"]], pending=[]), ensure_ascii=False))


def test_same_totals_different_route(tmp_path):
    p = expand(request("S"), capacity())
    changed = deepcopy(p)
    assert changed["trips"][0]["stops"][4] == "B02"
    changed["trips"][0]["stops"][4] = "B03"
    original = Store(tmp_path / "original.db")
    altered = Store(tmp_path / "altered.db")
    original.seed({PROJECT: p})
    altered.seed({PROJECT: changed})
    for role in ("lead", "topology", "layout"):
        assert view(original.describe(ALL), role) == view(altered.describe(ALL), role)
    with pytest.raises(ValueError, match=r"project.trips\[0\].stops\[4\]"):
        check_copy(p, altered.read([PROJECT])[PROJECT][1])
    args = dict(project_revision=1, digest=fingerprint(p), decision="离线核验")
    assert publish(args, original.read, inference=False)["problem"] == p
    with pytest.raises(ValueError, match="Frozen schedule changed"):
        altered.publish("wrong-route", key=BRIEF, expected_revision=0, request=args,
                        produce=partial(publish, args, inference=False),
                        validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]))
    assert altered.read([BRIEF, ORG]) == {BRIEF: (0, None), ORG: (0, None)}


CONFIRMED = "design_brief@1|project@1|all_recorded|pending=0"


@pytest.mark.parametrize("message,body,change", [
    (CONFIRMED, "", {}),
    ("尚未解决：污物转运不得经过综合候诊。", "", {}),
    (CONFIRMED.replace("brief@1", "brief@2"), "", {}),
    (CONFIRMED.replace("pending=0", "pending=1"), "", {}),
    (CONFIRMED + "，另有一项需要确认", "", {}),
    (CONFIRMED, "另需核对转运通道", {}),
    ("已完成", "", {}),
    (CONFIRMED, "", {"decision": "污物转运不得穿越综合候诊，尚未解决"}),
    (CONFIRMED, "", {"sharing": "须另行商定"}),
    (CONFIRMED, "", {"pending": ["转运限制"]}),
    (CONFIRMED, "", {"note": "隐含要求"}),
    (CONFIRMED, "", {"capacity": [30, 15, 0.7, 1.8]}),
    (CONFIRMED, "", {"brief": 2}),
    (CONFIRMED, "", {"changes": []}),
])
def test_decision_input(tmp_path, message, body, change):
    from experiments.autonomy_small.closure import verify, verify_decision
    from tools.campus import analyst_tool

    raw = request("S")
    params = capacity()
    if "decision" in change or "sharing" in change:
        params.update(change)
    elif change:
        params["decision"] = json.dumps(json.loads(params["decision"]) | change, ensure_ascii=False)
    if change:
        with pytest.raises(ValueError, match="size.program"):
            verify_decision(params, raw)
        return
    store = Store(tmp_path / "sizing")
    store.seed({PROJECT: raw})
    tool = analyst_tool(raw)
    artifact = store.publish("capacity", key=BRIEF, expected_revision=0, request=params,
                             produce=partial(publish, params, inference=False),
                             validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]))
    ref = dict(artifact=artifact, sources={PROJECT: 1})
    evidence = dict(task_id="size", agent="analyst", call_id="capacity", tool=tool.name, arguments=params,
                    artifact=artifact, receipt=dict(ok=True, data=artifact))
    declaration = dict(status="completed", message=message)
    call = dict(id="end", function=dict(name="finish", arguments=json.dumps(declaration)))
    receipt = dict(call_id="end", tool="finish", ok=True, data=declaration | {"completion": ref})
    state = dict(agent="analyst", status="completed", task_id="size", completion_type="requirements",
                 completion_scope=dict(operation="program"), completion_result=ref, evidence=[evidence],
                 result=message, messages=[dict(role="assistant", content=body, tool_calls=[call]),
                                           dict(role="tool", tool_call_id="end", content=json.dumps(receipt))])
    if body or message != CONFIRMED:
        with pytest.raises(ValueError, match="size.messages|size.finish"):
            verify(state, store)
    else:
        assert verify(state, store)["publication"] == ref


def test_transfer_requires_exact_frozen_programme():
    source = expand(request("S"), capacity())
    check_copy(source, deepcopy(source), "layout")
    changed = deepcopy(source)
    changed["rooms"].pop(next(iter(changed["rooms"])))
    with pytest.raises(ValueError, match="rooms"):
        check_copy(source, changed, "layout")
