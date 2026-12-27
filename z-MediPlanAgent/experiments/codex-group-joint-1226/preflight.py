"""Local-only falsification of the proposed shared-receiver revision."""
import sys
from axis import load
from baseline import save, inputs
from corner import alternatives
from joint import motif


def run(tag):
    p,d = inputs(193)
    g,sizes = d["graph"],d["sizes"]
    part = load("joint")
    groups = {r["id"]:r for r in part["contract"]["regions"]}
    rows = {}
    for rec in part["local"]:
        w = rec["witness"]
        if w.get("mode")!="joint":
            continue
        r = groups[rec["region"]]
        h = motif(g,sizes,r)
        choices = alternatives(p,g,sizes,r,h,w["seed"],w["budget"],return_side="--work" in sys.argv,
                               clearance="recess" if "--recess" in sys.argv else "boxed" if "--boxed" in sys.argv
                               else "free" if "--free" in sys.argv else "bay")
        if "--recess" not in sys.argv:
            assert choices[0]["cp"]["boxes"] == w["candidates"][0]["cp"]["boxes"]
        rows[r["id"]] = choices
        print(r["id"],[(a["cp"]["status"],a["result"]["accepted"],a["result"]["errors"],
              a["result"].get("enclosure",{}).get("unassigned_m2"),round(a["deterministic"],5))
              for a in choices],flush=True)
    save(f"{tag}/variants.json",rows)


if __name__=="__main__":
    run(sys.argv[1])
