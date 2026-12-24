"""Test the real selection and handoff functions in memory. Never publish a floor.
All inputs are local replays with explicit provenance, not Lead decisions.
"""

import sys
from hashlib import sha256
from unittest.mock import Mock
from tools.group_design import handoff
from tools.group_brief import FLOOR, ORG, BRIEF, STUDY
from agents.brief_design import choose
from layout_engine.validation import fingerprint
from layout_engine.building_review import itineraries
from .concept_metrics import routes
from .campaign09 import BATCH, setup, offline, log, write
from .cards09 import data
from .coop_audit import history


def exercise(label, src):
    f = BATCH / label
    d = data(label, src)
    s = d["s"]
    assert not s["replay"]["formal"]
    assert s["replay"]["source"] == d["r"]["database"]
    test = dict(source=src, formal=False, store_writes=0, model_requests=0, selected_by_lead=False)
    if not d["plan"]:
        return test | dict(status="no verified plan", errors=d["t"]["errors"])
    if s.get("engine") != "independent" or s["intent"].get("proposal"):
        return test | dict(status="local proposal requires fresh review")
    # Use the actual origin revisions, not the latest head of the completed run.
    h = history(f)
    state = {k: (rev, h[k, rev]) for k, rev in s["sources"].items()}
    rev = s["replay"]["source_study"]
    state[STUDY] = (rev, s)

    def read(keys):
        return {k: state.get(k, (0, None)) for k in keys}

    value = choose(
        dict(
            study_revision=rev,
            candidate=1,
            expected_revision=0,
            decision="本地接口回归测试。没有正式选案或设计授权。",
        ),
        read,
    )
    state[FLOOR] = (1, value)
    mock = Mock(read=read, read_revision=lambda key, n: (s,) if key == STUDY and n == rev else None)
    checked = handoff(mock)
    assert checked["check"]["plan_id"] == d["t"]["check"]["plan_id"] == value["delivery"]["geometry_sha256"]
    assert checked["floor"]["intent"]["binding"] == d["o"]["binding"]
    assert checked["floor"]["delivery"]["room_register"] == fingerprint(d["p"]["rooms"])
    assert sha256((f / "project.sqlite3").read_bytes()).hexdigest() == d["r"]["database"]
    return test | dict(
        status="in-memory contract passed",
        organization=s["sources"][ORG],
        geometry=checked["check"]["plan_id"],
    )


def work_paths(label, src):
    d = data(label, src)
    p = d["p"]
    plan = d["plan"]
    ck = d["t"]["check"]
    graph = d["s"]["intent"]["graph"]
    result = {}
    for title, names in [
        ("标本交接", ["采血", "标本接收", "检验"]),
        ("护理观察", ["护士站", "观察", "治疗"]),
        ("药事作业", ["药库", "调剂", "取药"]),
    ]:
        stops = [
            next(k for k, r in p["rooms"].items() if r["activity"] == a)
            for a in names
            if any(r["activity"] == a for r in p["rooms"].values())
        ]
        if len(stops) < 2:
            continue
        t = dict(role="staff", gate="staff", stops=stops, id=title)
        probe = p | dict(trips=[t])
        errors = []
        legs = itineraries(probe, graph, plan, ck, errors)
        if errors:
            result[title] = dict(errors=errors)
            continue
        x = routes(probe, plan, ck | dict(legs=legs))[title]
        x["crosses_public"] = sorted(
            {k for leg in legs[title] for k in leg if graph["nodes"][k]["group"] == "public"}
        )
        result[title] = x
    return result


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    for arg in sys.argv[1:]:
        label, src = arg.split(":")
        f = BATCH / label
        obs = exercise(label, src)
        if data(label, src)["plan"]:
            obs["supplemental_staff"] = work_paths(label, src)
            from layout_engine.clinical09 import concerns

            d = data(label, src)
            obs["clinical_review"] = concerns(d["p"], d["s"]["intent"], d["t"])
        write(f / ("contract-" + src), obs)
        print(
            label,
            src,
            obs["status"],
            [(k, x.get("legs", x.get("errors"))) for k, x in obs.get("supplemental_staff", {}).items()],
        )
        log(label + " / " + src + " 仅内存选案接口回归与员工路径复核，" + obs["status"] + "，无正式选案。")
