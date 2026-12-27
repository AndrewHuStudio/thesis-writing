"""Local preview of the proposed data scope. Does not issue requests or enable a transport."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = "99ea7ffecff0568760bea99dde5bd955d335cf513c8cfea669075489b255c719"


def aliases(keys, letter):
    return {k: f"{letter}{i:02}" for i,k in enumerate(keys,1)}


def minimal():
    raw = (HERE/"geometry/A-17/input.json").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("Only the reviewed 16-room design brief may be previewed")
    c = json.loads(raw)["compiled"]["problem"]["source_contract"]
    rooms = aliases(c["rooms"],"R")
    groups = aliases(c["groups"],"U")
    gates = aliases(c["entrances"],"G")
    pairs = lambda items: [[rooms[i],rooms[j]] for i,j in items]
    return dict(buildable_m2=c["buildable_area"],
                spaces={rooms[k]:dict(use=v["kind"],unit=groups[v["service"]],
                                      area_band_m2=[v["min_area"],v["max_area"]],min_short_m=v["mindim"])
                        for k,v in c["rooms"].items()},
                entrances={gates[k]:dict(role=v["role"],main=bool(v.get("primary")),
                                         specified_units=[groups[g] for g in v.get("groups",[])])
                           for k,v in c["entrances"].items()},
                required_walls=pairs([r["endpoints"] for r in c["required"]]),
                controlled_work_doors=pairs(c["source"]["local_rules"]["work_doors"]),
                planned_journeys=[dict(entrance=gates[j["gate"]],role=j["role"],
                                      sequence=[rooms[k] if k!="@" else "@" for k in j["stops"]])
                                  for j in c["journeys"]])


def preview():
    from history_service import Archive
    archive = Archive(HERE)
    samples = []
    for i,(query,metric) in enumerate([(dict(topic="network"),"cycle_rank"),
                                       (dict(topic="space",label="hall"),"aspect")],1):
        item = archive.search(query)
        v = item["metrics"][metric]
        samples.append(dict(alias=f"H{i:02}",query=query,metric=metric,n=v["n"],
                            source_count=v["sources"],q1_q2_q3=v["source_quantiles"][1:4]))
    return dict(approved=False, sent=False, example_only=True,case=minimal(),
                examples_if_requested=samples)


if __name__=="__main__":
    result = json.dumps(preview(),ensure_ascii=True,indent=2,allow_nan=False)
    (HERE/"disclosure_preview.json").write_text(result,encoding="ascii")
