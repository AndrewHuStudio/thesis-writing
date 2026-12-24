"""Only re-fit the failed exterior portal in a saved 09 trial. No store or model writes."""

from copy import deepcopy
import sys
from math import ceil, floor
from .campaign09 import BATCH, setup, offline, load, write, log
from .audit09 import history
from agents.layer_design import variants
from agents.scale_design import usage
from tools.traffic_claims import commitments
from tools.group_brief import BRIEF, ORG
from layout_engine.validation import fingerprint, measure
from layout_engine.brief_grid import exterior, prepare
from layout_engine.joint_search import operations
from layout_engine.site import anchors, approach_face
from layout_engine.openings import resolve_exterior
from layout_engine.floor_check import entries
from layout_engine.packing import Conflict


def recover(folder, source):
    h = history(folder)
    s = load(folder / source)
    b = h[BRIEF, s["sources"][BRIEF]]
    p = b["problem"]
    o = h[ORG, s["sources"][ORG]]["intent"]
    assert o["binding"] == s["replay"]["upstream"]
    last = s["search"][-1]
    solver = last["solver"]
    d = next(d for d, _ in variants(o, b) if d and d["variant"] == last["variant"])
    prepare(d)
    assert d["graph"] == solver["compiled"] and d["concept"] == solver["geometry_input"]
    intent = o | dict(
        version=d["graph"]["version"],
        graph=d["graph"],
        sizes=d["sizes"],
        internal=d["internal"],
        concept=d["concept"],
        claims=[],
        resolved=d["access"],
    )
    prev = solver["initial"]["plan"]
    check = measure(p, intent, prev)
    assert not check["errors"] and check["plan_id"] == solver["initial"]["plan_id"]
    audit = exterior(p, prev, d)
    alerts = audit["alerts"]
    assert len(alerts) == 1 and alerts[0].startswith("门位偏离来向 ")
    key = alerts[0].split()[-1]
    face = approach_face(p, key)
    axis = 1 - face % 2
    door = next(e for e in prev["doors"] if e.get("anchor") == key)
    lo, hi = prev["boxes"][door["a"]][axis::2]
    anchor = anchors(p)[key][axis]
    allow = 9 if not p["commission09"]["beds"] else 17.5
    samples = [
        k / 10
        for k in range(
            ceil(10 * max(lo + 1.2, anchor - allow)), floor(10 * min(hi - 1.2, anchor + allow)) + 1
        )
    ]
    trace = []
    for pos in sorted(samples, key=lambda u: abs(u - door["point"][axis])):
        new = deepcopy(prev)
        target = next(e for e in new["doors"] if e["id"] == door["id"])
        target["point"][axis] = pos
        gates = entries(new)
        try:
            resolve_exterior(p, new | dict(doors=gates, columns=[]))
        except Conflict:
            continue
        target["path"] = next(e["path"] for e in gates if e["id"] == door["id"])
        assert all(x == y for x, y in zip(prev["doors"], new["doors"]) if x["id"] != target["id"])
        ck = measure(p, intent, new)
        test = exterior(p, new, d)
        issues = ck["errors"] + test["alerts"]
        trace.append(dict(position=pos, errors=issues))
        if issues:
            continue
        op = operations(p, d, new, ck)
        if op["issues"] or op["entry"]["review"]:
            continue
        assert new["boxes"] == prev["boxes"] and new["columns"] == prev["columns"]
        trial = dict(
            plan=new, check=ck, errors=[], usage_scope=usage(ck, p, b), claims=commitments(intent, ck)
        )
        return dict(
            intent=intent,
            sources=s["sources"],
            trials=[trial],
            search=s["search"],
            replay=s["replay"]
            | dict(
                type="local exterior repair only",
                formal=False,
                parent=source,
                before=audit,
                after=test,
                trace=trace,
                changed_door=key,
                unchanged_boxes=fingerprint(new["boxes"]),
            ),
        )
    raise RuntimeError("no verified portal")


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    folder, src, out = sys.argv[1:]
    result = recover(BATCH / folder, src)
    write(BATCH / folder / out, result)
    print(result["replay"]["trace"][-1], result["trials"][0]["check"]["footprint"])
    log(folder + " 已对已存同题失败候选做门位局部复核，房间和柱位冻结，未发布。见 " + out)
