"""Read-only submodel deletion diagnostics. No geometry is used to initialize a design."""
import json
from pathlib import Path
from probe import ACCEPTANCE, ROOT, inputs, digest, source, save, coordinate, structural_limits, entry_limits
from probe import section_option
from layout_engine.floor_concept import owner

HERE = Path(__file__).resolve().parent
p,d = inputs(80)
g,c,s = d["graph"],d["concept"],d["sizes"]
base = ACCEPTANCE / "codex-cleanup-1226/08/registered/80.json"
baseline = json.loads(base.read_bytes())
assert digest(source(80)) == baseline["metadata"]["input_sha256"]
study = baseline["study"]
event = study["search"][0]["solver"]["events"][1]
q = event["position"]["partition"]["joint_macro"]
inv = json.loads((ACCEPTANCE/"codex-layout-independent-1226/final/80-inventory.json").read_bytes())
assert all(r["status"] == [x["result"]["status"] for x in inv[k]]
           for k, r in study["search"][0]["solver"]["locals"].items())
pool={k: [inv[k][i] for i in slots] for k, slots in event["options"].items()}
g1 = g | dict(nodes={k: v if owner(g,k) in pool else v | dict(group="back") for k,v in g["nodes"].items()})
orig = {k for k in g["nodes"] if g["nodes"][k]["group"] in ("back","public")}

def run(selected, section=True, extra=(), budget=.7, remove=(), dynamic=False):
    nodes = {k: v for k, v in g1["nodes"].items() if owner(g1,k) in selected}
    edges = [e for e in g1["relations"] if e["a"] in nodes and (e["b"] in nodes or e["b"].startswith("@"))
             and e["id"] not in remove]
    graph = g1 | dict(nodes=nodes, relations=edges)
    concept = c | dict(orientation={k:v for k,v in c["orientation"].items() if k in nodes},
                       clear_span=[k for k in c["clear_span"] if k in nodes],
                       exterior_uses=[r for r in c["exterior_uses"] if r["node"] in nodes])
    concept.pop("form")
    opts = {k: pool[k] for k in selected if k in pool}
    def guard(m, r):
        structural_limits(m, r, concept)
        if "HALL" in r:
            entry_limits(m, r, c)
        if section:
            section_option(m, {k:v for k,v in r.items() if k not in extra}, g,s,c,1)
    problem = p if {"BK_LOG","BK_STAFF","BK_WASTE","HALL"} <= selected else dict(layout_site=p["layout_site"])
    trial = coordinate(problem, graph, s, opts, budget=budget, seed=q["seed"], gate_anchor_tolerance=c["pitch"],
                       exact=True,compact_occupancy=True,report_time=True,constrain=guard,frontage_probe=dynamic)
    print(trial["status"],round(trial["deterministic"],4),sorted(selected),extra,remove,flush=True)
    return trial

if __name__=="__main__":
    st = {"HALL","MAINW","BK_STAFF","VERT","WRX","_PUB_0"}
    for extra in ({"_dispense_0","BK_LOG"},{"_CORE_0"},{"_OPS_BK_LOG_0","BK_LOG","_dispense_0"},
                  {"_staff3_0_0","_staff5_0_0","_staff5_5_0","DX09","IM07","SU07","CORE04","ENT06"},
                  orig,orig|{"_dispense_0"},orig|{"_dispense_0","_CORE_0"},orig|{"_dispense_0","_CORE_0","CARE05","LAB02"}):
        run(st|extra,budget=1.4)
    print("done",flush=True)
