"""Explicit local feedback on the new north alternative; no other runs affected."""

from .plates10b import W, ROOT, load
from .morph10 import CASES, formulate, offline
from .search10b import log
from layout_engine.arrival10b import recess, run
from shapely import box
import json, sys, time
from layout_engine.form_intent import public_network
from layout_engine.validation import fingerprint
import networkx as nx


def test(label, moves, rigid):
    f = json.loads((ROOT / "frozen.json").read_bytes())
    t = load("03n")
    row = t["result"]
    d = formulate(f["options"][1], CASES[t["case"]])
    assert recess(f["problem"], row, designation="entry court") is None
    site = recess(f["problem"], row, designation="unprogrammed")
    assert site and not recess(f["problem"], row, designation="unprogrammed", protected=[box(*site["strip"])])
    assert label.isalnum() and rigid in ("fixed", "flex") and moves and set(moves) <= set("01")
    start = time.perf_counter()
    result = run(f["problem"], d, row, site, moves, rigid == "fixed")
    pos = result["trace"]["steps"][-1].get("position", result["trace"]["initial"])
    out = t | dict(
        case="arrival",
        mode="local",
        seconds=round(time.perf_counter() - start, 3),
        result=result,
        coarse=pos,
        errors=result["errors"],
        moves=moves,
        policy=rigid,
    )
    if not result["errors"]:
        out["concept"] = result["intent"]["concept"]
        g = result["intent"]["graph"]
        net = public_network(g)
        out.update(
            graph=fingerprint(g),
            links=list(net.edges()),
            paths=list(nx.all_simple_paths(net, "MAIN", "CLIN")),
        )
    with (W / (label + ".json")).open("x", encoding="utf8") as fp:
        json.dump(out, fp, ensure_ascii=False)
    print(site)
    log(
        f"{label} 03n 入口再分配，{moves} {rigid}，状态 {[(s['status'],s.get('errors',[])[:1])for s in result['trace']['steps']]}，楼面 {result.get('check',{}).get('footprint')}"
    )


if __name__ == "__main__":
    sys.addaudithook(offline)
    for token in sys.argv[1:]:
        test(*token.split(":"))
