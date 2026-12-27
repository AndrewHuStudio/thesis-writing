"""Same-run movable clinical frontages, all original entry hosts. Diagnostics only."""
import json
import sys
from pathlib import Path
from itertools import product
import networkx as nx

HERE = Path(__file__).resolve().parent
JOINT = HERE.parent / "codex-group-joint-1226"
sys.path.insert(0,str(JOINT))
from baseline import inputs, replay
sys.path[:0] = [str(HERE),str(JOINT)]
from joint import subgraph, site_guard, coordinate, structural_limits, motif
from entrance import offer
from layout_engine.floor_check import assemble
from layout_engine.coordination_graph import rotations
from layout_engine.traffic import validate_graph
from layout_engine.validation import fingerprint
from layout_engine.orthogonal import FACES

WORK = replay.ACCEPTANCE / HERE.name


def read193(tag):
    study = json.loads((WORK / tag / "study.json").read_bytes())
    d = study["compiled"]
    p = d["problem"]
    net = d["staff_network"]
    assert net["source"] == fingerprint(inputs(193)[1]["graph"])
    first = study["geometry_trial"]["search"]["events"][0]["position"]["partition"]
    regions = {r["id"]:r for r in first["contract"]["regions"]}
    groups = {}
    for v in first["local"]:
        reg = regions[v["region"]]
        h = motif(d["graph"],d["sizes"],reg)
        if not h or not v["offer"]:
            continue
        rows = [offer(reg["id"],reg["members"],d["graph"],q["cp"]["boxes"])
                for q in v["witness"]["candidates"] if q["result"]["accepted"]]
        groups[reg["id"]] = dict(region=reg,h=h,rows=rows)
    return p,d,groups


def choose_pairs(d, groups):
    net = d["staff_network"]
    branches = nx.Graph(net["connections"])
    for a,b in nx.bfs_edges(branches,net["root"]):
        sets = [[k for k,v in groups.items() if v["h"]["staff"] == node] for node in (a,b)]
        for x,y in product(*sets):
            if groups[x]["h"]["patient"] == groups[y]["h"]["patient"]:
                yield x,y


def pair(p,d,groups,selected, *, seed=17,budget=1.1, full=False, aligned=True, exact_pose=True,
         pressure=None, review=True):
    net = d["staff_network"]
    pitch, g, s = net["pitch"],d["graph"],d["sizes"]
    tree = nx.Graph(net["connections"])
    trunk = {e["a"] for e in g["relations"] if e["type"]=="interface"}
    a,b = [groups[x]["h"]["staff"] for x in selected]
    patient = groups[selected[0]]["h"]["patient"]
    trunk.add(patient)
    trunk.update(nx.shortest_path(tree,net["root"],b))
    if full:
        trunk.update(net["nodes"])
        trunk.update(net["skeleton"])
    owner = {k:rid for rid in selected for k in groups[rid]["region"]["members"]}
    local = validate_graph(subgraph(g, trunk | set(owner), gates=True))
    work = local | dict(nodes={k:v | dict(group=owner[k]) if k in owner else v
                               for k,v in local["nodes"].items()})
    sizes = {k:s[k] for k in local["nodes"]}
    options = {rid:groups[rid]["rows"] for rid in selected}

    def limits(m,r):
        structural_limits(m,r,d["concept"])
        site_guard(m,{k:v for k,v in r.items() if k in trunk},g,sizes,pitch)
        if pressure:
            pressure(m,r)
        if aligned:
            # Two opposing landings on one distributor. Dimensions, gates,
            # columns, and other trunks remain to be solved on the real site.
            left, right, front = r[a], r[b], r[patient]
            m.add(left[1]==front[3])
            m.add(right[1]==front[3])
            m.add(left[0]==front[0])
            m.add(right[2]==front[2])
            m.add(left[2]==right[0])
            if exact_pose:
                m.add(left[3]==right[3])
    poses = {}
    if aligned:
        for rid,side in zip(selected,(2,0)):
            h = groups[rid]["h"]
            valid = []
            for j,(cells,faces) in enumerate(z for row in options[rid] for z in rotations(row)):
                if set(faces.values())=={side} and cells[h["work"]][1] > cells[h["wait"]][1]:
                    valid.append(j)
            if not valid:
                return
            poses[rid] = valid
    cp = coordinate(p,work,sizes,options,exact=True,compact_occupancy=True,report_time=True,
                    pose_domains=poses,constrain=limits,budget=budget,seed=seed,
                    frontage_probe=True,gate_anchor_tolerance=pitch)
    result = dict(graph=local, sizes=sizes, placement=cp, staff_nodes=list(net["nodes"]),
                  pitch=pitch, seed=seed, budget=budget, selected=selected, aligned=aligned,
                  full_skeleton=full, poses=poses)
    if review and "boxes" in cp:
        result["assembled"] = assemble(p,local,sizes,cp|dict(gate_anchor_tolerance=pitch),pitch,seed)
    return result


def main(tag,label,full=False,aligned=True,exact_pose=True):
    directory = WORK / label
    directory.mkdir(exist_ok=False)
    p,d,groups = read193(tag)
    print("accepted",[(i,r["h"]["feedback"]["service"],r["h"]["patient"],
                      r["h"]["staff"],len(r["rows"])) for i,r in groups.items()],flush=True)
    for i,pair_ids in enumerate(choose_pairs(d,groups)):
        result = pair(p,d,groups,pair_ids,full=full,aligned=aligned,exact_pose=exact_pose)
        if not result:
            continue
        cp = result["placement"]
        row = result.get("assembled",{})
        print(i,pair_ids,cp["status"],round(cp["deterministic"],4),
              row.get("enclosure",{}).get("unassigned_m2"),row.get("errors",[])[:3],
              {k:r for k,r in cp.get("state",{}).items() if k not in pair_ids},flush=True)
        replay.save(directory/f"{i}.json", result)


if __name__ == "__main__":
    main(sys.argv[1],sys.argv[2],"--full" in sys.argv,"--free" not in sys.argv,"--step" not in sys.argv)
