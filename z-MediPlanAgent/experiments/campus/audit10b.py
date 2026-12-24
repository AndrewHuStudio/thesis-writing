"""Offline forensic comparison only. Import separately from candidate generation."""

import json
from pathlib import Path
from .audit10 import review
from .search10b import W, ROOT
from layout_engine.validation import fingerprint


def read(p):
    return json.loads(p.read_bytes())


root = ROOT
w = W


def canonical(h):
    e = h["events"][2]
    b = e["position"]["boxes"]
    result = {}
    for k in e["options"]:
        ids = h["locals"][k]["rooms"]
        frames = []
        for i in (0, 1):
            for x in (-1, 1):
                for y in (-1, 1):
                    arr = {s: [(x * r[i], y * r[1 - i]) for r in (b[s][:2], b[s][2:])] for s in ids}
                    ox = min(a for row in arr.values() for a, v in row)
                    oy = min(v for row in arr.values() for a, v in row)
                    frames.append(
                        tuple(
                            (
                                s,
                                tuple(sorted(round((a - ox) * 10) for a, v in arr[s])),
                                tuple(sorted(round((v - oy) * 10) for a, v in arr[s])),
                            )
                            for s in sorted(ids)
                        )
                    )
        result[k] = min(frames)
    return result


def probe(labels):
    old = read(ROOT / "03b.json")["result"]["search"]
    original = read(ROOT / "07b.json")["result"]["search"]
    items = {}
    for label in labels:
        t = read(W / (label + ".json"))
        h = t["result"]["search"]
        e = h["events"][2]
        items[label] = dict(
            same_inventory=canonical(h) == canonical(old),
            same_as_failed=e["position"]["state"] == original["events"][2]["position"]["state"],
            same_as_witness=e["position"]["state"] == old["events"][2]["position"]["state"],
            selected=fingerprint(e["options"]),
            decisions=e["position"].get("chosen"),
            errors=e["errors"],
            fixed=len(h["events"][-1].get("neighbourhood", {}).get("fixed", [])),
            repair=[(v["scope"], v["status"], v.get("accepted", False)) for v in e["repair"]],
        )
    return items


def assess():
    result = {}
    data = read(ROOT / "frozen.json")
    for j in sorted(W.glob("[0-9][0-9][a-z].json")):
        t = read(j)
        ctl = t["control"].copy()
        ctl.pop("branch_policy", None)
        assert data["control"] == ctl
        item = review(t, data)
        if "plan" in item:
            plan = t["result"]["plan"]
            if t["concept"].get("court"):
                y = plan["courts"][0]
                assert not y["accessible"] and set(t["concept"]["court"]["fronts"]) <= set(y["borders"])
            assert len(item["plan"]["legs"]) == 9
        result[j.stem] = item
    return result


def certify(record=False):
    import networkx as nx
    from copy import deepcopy
    from .plates10b import load
    from layout_engine.floor_concept import failures

    a = assess()
    check = probe(["01a", "01b", "02a", "03n", "03s"])
    assert all(row["same_inventory"] for k, row in check.items() if k != "03s")
    assert check["01a"]["same_as_failed"] and all(check[k]["same_as_witness"] for k in ("01b", "02a", "03n"))
    assert (
        a["02a"]["plan"]["plan_id"]
        == a["03n"]["plan"]["plan_id"]
        == read(ROOT / "03b.json")["result"]["check"]["plan_id"]
    )
    assert a["03s"]["plan"]["plan_id"] == read(ROOT / "07a.json")["result"]["check"]["plan_id"]
    for k in ("03n", "03s", "04a", "04b"):
        for e in load(k)["result"]["search"]["events"]:
            spent = e["position"].get("deterministic", 0) + e.get("screened_out", {}).get(
                "candidate", {}
            ).get("deterministic", 0)
            assert spent <= load(k)["control"]["global"] + 0.05

    def trial(k):
        return load(k)["result"]["search"]["events"][1]["position"]["boxes"]

    assert trial("02b") == trial("04a") == trial("04b")
    facts = {"comparison": check, "runs": a, "raw": fingerprint(trial("02b"))}
    if all("plan" in a[k] for k in ("04a", "04b")):
        assert a["04a"]["plan"]["plan_id"] == a["04b"]["plan"]["plan_id"]
        t = load("04a")
        z = t["result"]["plan"]
        g = t["result"]["intent"]["graph"]
        assert len(z["courts"]) == 1 and len(a["04a"]["plan"]["actual"]) == 2
        drop = next(d for d in z["doors"] if {d["a"], d["b"]} == {"WALK", "LINK"})
        bad = z | dict(doors=[d for d in z["doors"] if d != drop])
        assert any(s.startswith("public connection") for s in failures(t["concept"], bad, g))
        assert "unplanned or missing court" in list(failures(t["concept"], z | dict(courts=[]), g))
        facts["negative"] = ["opening removed", "court removed"]
    if record:
        with (W / "admission.json").open("x", encoding="utf8") as fp:
            json.dump(facts, fp, ensure_ascii=False)
    print({k: v.get("plan", {}).get("plan_id", "")[:20] or v["errors"][:2] for k, v in a.items()})


if __name__ == "__main__":
    import sys

    certify("--record" in sys.argv)
