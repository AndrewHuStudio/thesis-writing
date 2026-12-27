"""Isolate the conditional 80-room macro failure using the original booking data."""
import sys
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "experiments/codex-layout-independent-1226"))
from inventory import inputs
from replay import ACCEPTANCE, digest, source, save
from layout_engine.front_options import inventory
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_concept import structural_limits
from layout_engine.joint_search import entry_limits
from layout_engine.brief_grid import section_option


def case():
    base = ACCEPTANCE / "codex-cleanup-1226/08/registered/80.json"
    baseline = json.loads(base.read_bytes())
    assert digest(source(80)) == baseline["metadata"]["input_sha256"]
    study = baseline["study"]
    event = study["search"][0]["solver"]["events"][1]
    q = event["position"]["partition"]["joint_macro"]
    control = study["trials"][0]["control"]
    p, d = inputs(80)
    unit = "_PUB_0"
    offers = inventory(d["graph"], d["sizes"], unit, control)
    assert [o["result"]["status"] for o in offers] == study["search"][0]["solver"]["locals"][unit]["status"]
    slot, = event["options"][unit]
    pub = offers[slot]
    assert pub["result"]["status"] == "verified"
    return p, d, {unit: [pub]}, q, dict(baseline=baseline["metadata"], turn=1, slot=slot, source=str(base.relative_to(ROOT)),
                                      seed=q["seed"], control=control, ports=pub["ports"],
                                      local_boxes=pub["result"]["plan"]["boxes"])


def probe(p, d, pool, q, result):
    g, c = d["graph"], d["concept"]
    nodes = {k: v for k, v in g["nodes"].items() if k in {"HALL", "BK_STAFF", "MAINW", "WRX", "VERT"} or v["group"] in pool}
    edges = [e for e in g["relations"] if e["a"] in nodes and (e["b"] in nodes or e["b"].startswith("@"))]
    graph = g | dict(nodes=nodes, relations=edges)
    concept = dict(pitch=c["pitch"], orientation=c["orientation"], min_length=c["min_length"],
                   clear_span=["HALL", "MAINW", "WRX", "VERT"], reserve_domain=c["reserve_domain"],
                   exterior_uses=[r for r in c["exterior_uses"] if r["node"] in nodes])
    def run(section):
        def guard(m, r):
            structural_limits(m, r, concept)
            entry_limits(m, r, c)
            if section:
                section_option(m, r, g, d["sizes"], c, 1)
        return coordinate(dict(layout_site=p["layout_site"]), graph, d["sizes"], pool, budget=1.0,
                          seed=q["seed"], gate_anchor_tolerance=c["pitch"], exact=True,
                          compact_occupancy=True, report_time=True, constrain=guard)
    result["relations"] = [e for e in edges if e["a"] in ("HALL", "BK_STAFF")]
    for section in (True, False):
        trial = run(section)
        result["section_" + str(section)] = trial
        print("80 turn 1 subgraph", section, trial["status"], trial.get("state"), flush=True)


if __name__ == "__main__":
    args = case()
    probe(*args)
    save(HERE / (sys.argv[1] + ".json"), args[-1])
