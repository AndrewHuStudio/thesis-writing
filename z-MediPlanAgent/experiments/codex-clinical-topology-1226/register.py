"""Read-only comparison per scheduled room including both fixed and measured access."""
import csv
from collections import Counter
import json
from cases import HERE, inputs, replay
from routes import Routes, audit
from layout_engine.clinical_routes import clinical_witness
from layout_engine.traffic import OPENINGS

USERS = {"patient":"患", "staff":"医", "logistics":"洁", "waste":"污"}


def path(step, attr="cells"):
    return " → ".join(step[attr]) if step else ""


def rooms(n):
    frozen, args = replay.source(n)
    b = frozen["design_brief"][1]
    original = b["problem"]
    p,d = inputs(n)
    d0 = inputs(n, revised=False)[1]
    assert len(p["rooms"]) == n
    before = Routes(p,d0,None)
    after = Routes(p,d,None)
    for arm,compiled in [("old",d0),("new",d)]:
        prior = json.loads((HERE/"routes"/f"{n}-{arm}.json").read_bytes())
        current = audit(p,compiled)
        assert all(current[k] == prior[k] for k in ("graph_id","counts","roles","clinics","trips","obligations"))
    picks = {}
    for e in d["graph"]["relations"]:
        if "clinical_route" in e and e["level"] == "must":
            proof = clinical_witness(d["graph"], e)
            assert proof
            picks[e["b"]] = e | dict(proof=proof)
    geo = {}
    for f in sorted((HERE/"local"/"verified").glob("*.json")):
        pair = json.loads(f.read_bytes())
        if pair["old"]["task"] == n:
            for k in pair["old"]["rooms"]:
                assert k not in geo
                geo[k] = pair
    metrics = {}
    for arm, model in [("old",before),("new",after)]:
        measured = Counter()
        for e in model.g["relations"]:
            if e["level"] == "must" and e["type"] in OPENINGS:
                measured[e["type"]] += 1
        metrics[arm] = dict(openings=measured, nodes=len(model.g["nodes"]))
    replay.save(HERE/"inputs"/f"{n}-brief.json", dict(
        task=n, registered_study=args, source_sha256=replay.digest([frozen,args]),
        room_list=original["rooms"], site=original["layout_site"], gross=p["gross"], trips=p["trips"],
        model={k:v for k,v in b["prediction"].items() if k in (
            "model","status","input_sha256","feature_protocol","seed","checkpoint_sha256","budget","selection")},
        comparison=metrics, role_proofs=picks))
    print(n, len(geo), len(picks), metrics, flush=True)

    def permissions(model, k):
        return "".join(symbol for role,symbol in USERS.items() if model.gate_path(role,k)) or "无"

    for key,r in p["rooms"].items():
        row = dict(任务房数=n, 科室=r["service"], 编号=key, 名称=r["name"],
                   任务类型=original["rooms"][key]["kind"], 面积下界或有效下界=d["sizes"][key]["area"],
                   面积上界或有效上界=d["sizes"][key]["cap"],
                   原策划区间=str(r.get("range_m2","")), 旧图入口可达角色=permissions(before,key),
                   新图入口可达角色=permissions(after,key), 患者窗口终点="是" if after.gate_path("patient","$"+key) else "",
                   医护组织="", 图谱患者经候诊="", 图谱医护到办公="", 旧图办公至诊室="", 新图办公至诊室="",
                   局部证据="", 旧局部实门可达角色="", 新局部实门可达角色="",
                   旧局部净面积="", 新局部净面积="", 旧局部办公避候诊="", 新局部办公避候诊="",
                   新局部门号="", 新局部门中心米="", 整层实测="无坐标")
        if key in picks:
            e = picks[key]
            proof = e["proof"]
            row.update(医护组织={"shared":"受控共享","independent":"独立"}[e["clinical_route"]["mode"]],
                       图谱患者经候诊=" → ".join(proof["patient_arrival"] + proof["patient"][1:]),
                       图谱医护到办公=" → ".join(proof["arrival"]),
                       旧图办公至诊室=path(before.path("staff",e["a"],key)),
                       新图办公至诊室=" → ".join(proof["staff"]))
        if key in geo:
            for arm, prefix in [("old","旧"),("new","新")]:
                record = geo[key][arm]
                row["局部证据"] = "local/verified/" + record["label"] + ".json"
                row[prefix+"局部净面积"] = record["review"]["areas"][key]
                allowed = {x["role"] for x in record["walks"]["gates"].values()
                           if (step := x["local_rooms"].get(key)) and step.get("polyline")}
                row[prefix+"局部实门可达角色"] = "".join(v for k,v in USERS.items() if k in allowed) or "无"
                if key in picks:
                    leg = record["walks"]["clinics"][key]["no_wait"]
                    row[prefix+"局部办公避候诊"] = path(leg, "via") or "不通"
                    if arm == "new":
                        row.update(新局部门号=" → ".join(leg["cuts"]), 新局部门中心米=str(leg["centres"]))
        yield row


if __name__ == "__main__":
    rows = [row for n in (46,80,193) for row in rooms(n)]
    assert len(rows) == 319
    assert sum(bool(x["医护组织"]) for x in rows) == 91
    assert sum(bool(x["新局部门号"]) for x in rows) == 13
    with (HERE/"rooms.csv").open("w",encoding="utf-8-sig",newline="") as f:
        table = csv.DictWriter(f, fieldnames=list(rows[0]))
        table.writeheader()
        table.writerows(rows)
