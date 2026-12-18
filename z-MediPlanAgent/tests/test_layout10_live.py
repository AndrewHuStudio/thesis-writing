"""Boundary checks for the Layout10 research role bundle (no language model required)."""

from functools import partial

import pytest

from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from experiments.layout10.test_agent import live


def issue(store, tool, **kwargs):
    from tools.layout10.agents import ARTIFACTS

    spec = ARTIFACTS[tool.publishes]
    revision = store.read([tool.publishes])[tool.publishes][0]
    args = dict(expected_revision=revision, **kwargs)
    return store.publish(
        f"{tool.name}_{revision}",
        key=tool.publishes,
        expected_revision=revision,
        request=[tool.name, args],
        produce=partial(tool.run, args),
        validate=partial(validate_value, tool.publishes, spec),
        dependencies=spec.dependencies,
    )


def test_client_schedule_preserved_and_no_stale_topology(tmp_path):
    from tools.layout10.agents import ORGANIZE, PROGRAM

    case = live("trial")[2]
    store = Store(tmp_path / "agent.sqlite3")
    store.seed({"project": case})
    with pytest.raises(ToolError, match="client"):
        issue(store, PROGRAM, rows=[["全科", "诊室", "consultation", 18, 18]], decision="replace")
    issue(store, PROGRAM, rows=[], decision="沿用原任务书")
    assert store.read(["program"])["program"][1]["schedule"] == case["schedule"]
    issue(store, ORGANIZE, required=[], strategy="compact", decision="保留客户硬条件")
    assert store.read(["organization"])["organization"][1]["required"] == [["药房", "取药区"]]
    issue(store, PROGRAM, rows=[], decision="再确认功能指标")
    assert store.describe(["organization"])["organization"][2] is True


def test_a_clinic_cannot_disappear_or_trade_places_with_another_clinic():
    from tools.layout10.agents_design import discrepancies

    row = {"group": "全科", "name": "诊室", "kind": "consultation", "count": 2, "area": 18}
    clinic = {
        "group": "全科",
        "name": "诊室",
        "kind": "consultation",
        "id": "clinic",
        "net": 18,
        "target": 18,
    }
    good = [clinic, dict(clinic, id="clinic2"), {"kind": "corridor", "id": "aisle"}]
    assert not discrepancies([row], good)
    assert discrepancies([row], good[1:])
    assert discrepancies([row], [clinic, dict(clinic, id="clinic2", group="内科")])
    assert discrepancies([row], [clinic, dict(clinic, id="clinic2", net=17.98)])
    assert discrepancies([row], [clinic, clinic])


def test_commission_requires_selected_plan_and_independent_review(tmp_path):
    from core.completion import CompletionContext
    from experiments.layout10.live import commission
    from experiments.layout10.live_validation import validate
    from tools.layout10.agents import ORGANIZE, PROGRAM
    from tools.layout10.agents_design import ASSESS, EXPLORE, SELECT
    from tools.layout10.agents_runtime import MILESTONES, bundle

    case = live("pilot-10")[2]
    store = Store(tmp_path / "design.sqlite3")
    store.seed({"project": commission(case)})
    runtime = bundle(None, store)
    tools = {agent: set(a.tools) for agent, a in runtime.agents.items()}
    assert ASSESS.name not in tools["layout"]
    assert SELECT.name not in tools["lead"]
    assert EXPLORE.name not in tools["reviewer"]
    proof = []

    def publish(tool, **args):
        ref = issue(store, tool, decision="验收", **args)
        proof.append(
            {
                "agent": MILESTONES[ref["key"]][0],
                "artifact": ref,
                "tool": tool.name,
                "receipt": {"ok": True},
                "call_id": str(len(proof)),
            }
        )

    def completion():
        standard = runtime.completion_standards["commission"]
        return standard.check(CompletionContext({}, tuple(proof), store.read))

    publish(PROGRAM, rows=[])
    publish(ORGANIZE, required=[], strategy="flow")
    publish(EXPLORE, seed=10)
    publish(SELECT, candidate=1)
    assert completion().reason
    publish(ASSESS, verdict="revise", return_to="layout")
    assert completion().reason
    publish(ASSESS, verdict="accept", return_to="none")
    assert completion().reason is None
    tested, plan = validate(case, store.describe(list(MILESTONES)))
    assert tested["ok"] and tested["rooms"] == 17
    assert plan["metrics"]["collisions"] == 0
    from experiments.layout10.live_validation import next_request

    task, order = next_request(store.describe(list(MILESTONES)), "edit-proof-10")
    edits = bundle(None, store, order=order)
    assert edits.agents["lead"].delegates == ("layout", "reviewer")
    assert EXPLORE.name not in edits.agents["layout"].tools
    publish(
        edits.tools["amend_opening"], room_id=task["room_id"], action=task["action"], door_id=task["door_id"]
    )
    assert store.describe(["review"])["review"][2]
    publish(SELECT, candidate=1)
    publish(ASSESS, verdict="accept", return_to="none")
    tested, updated = validate(case, store.describe(list(MILESTONES)), task=task, order=order)
    assert tested["ok"]
    assert tested["edit"]["changed_doors"] == [task["door_id"]]
    assert updated["parent"] == plan["digest"]
    standard = edits.completion_standards["commission"]
    assert standard.check(CompletionContext({}, tuple(proof[-3:]), store.read)).reason is None
    move, next_order = next_request(store.describe(list(MILESTONES)), "exchange-proof", move=True)
    rerun = bundle(None, store, order=next_order)
    publish(rerun.tools["exchange_rooms"], room_id=move["first_id"], other_room_id=move["second_id"])
    publish(SELECT, candidate=1)
    publish(ASSESS, verdict="accept", return_to="none")
    standard = rerun.completion_standards["commission"]
    assert standard.check(CompletionContext({}, tuple(proof[-3:]), store.read)).reason is None
    verified, third = validate(case, store.describe(list(MILESTONES)), task=move, order=next_order)
    assert verified["ok"] and len(verified["moved"]) == 2 and task["door_id"] in verified["prior_doors"]
    assert third["revision"] == 3 and third["parent"] == updated["digest"]
    publish(ORGANIZE, required=[], strategy="daylight")
    assert completion().reason
