"""Repeat the exact detailed round from a failed study under two scheduling rules."""

import sys
from unittest.mock import patch
from .campaign09 import setup, BATCH, load, write, log, offline
from .audit09 import history
from tools.group_brief import BRIEF, ORG, STUDY
from agents.layer_design import variants
from layout_engine.brief_grid import prepare
from layout_engine import layer_search
from layout_engine.validation import fingerprint


def compare(folder):
    h = history(folder)
    s = h[STUDY, 1]
    b = h[BRIEF, s["sources"][BRIEF]]
    o = h[ORG, s["sources"][ORG]]["intent"]
    d, _ = next(variants(o, b))
    prepare(d)
    ctl = s["trials"][0]["control"] | dict(brief09=True, estimate_groups=True, rounds=2)
    source = s["search"][0]["solver"]
    assert d["graph"] == source["compiled"] and d["concept"] == source["geometry_input"]
    base = layer_search.reserve(d["effective"], d["graph"], d["sizes"], d["concept"], ctl)
    pool = layer_search.local_options(d["graph"], d["sizes"], base[1], base[0]["state"], ctl)

    def sign():
        return fingerprint(
            {u: [[v["ports"], v["result"].get("plan")] for v in items] for u, items in pool[0].items()}
        )

    key = sign()
    out = dict(source=fingerprint(d["graph"]), pool=key, control=ctl)

    def assess(p, g, sizes, c, q, ctl, seed):
        return dict(errors=["coordinate probe only"]), []

    with (
        patch.object(layer_search, "reserve", return_value=base),
        patch.object(layer_search, "local_options", return_value=pool),
        patch.object(layer_search, "assess", assess),
    ):
        for flag in (True, False):
            r = layer_search.solve(b["problem"], d, ctl | dict(all_turn_area=flag))
            assert key == sign()
            out[str(flag)] = r["search"]["events"][-1]
    assert out["True"]["options"] == out["False"]["options"]
    return out


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    f = BATCH / sys.argv[1]
    r = compare(f)
    write(f / "coordination_probe.json", r)
    msg = (
        "同版首组织，固定本地候选，第二回合使用与推迟全层面积累计约束，拼合状态 "
        + str([r[k]["position"]["status"] for k in ("True", "False")])
        + "。只比较精排定位，未经复核不作为平面。"
    )
    log(msg)
    print(msg)
