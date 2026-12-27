"""Frozen local commission from the project brief. No design geometry."""
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from tools.commission_contract import normalize_context, compile_project

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "b-任务书/片区综合医院建筑设计任务书.docx"


def source_rows():
    with ZipFile(SOURCE) as z:
        xml = ET.fromstring(z.read("word/document.xml"))
    for tr in xml.iterfind(".//{*}tr"):
        row = ["".join(c.itertext()) for c in tr.findall("{*}tc")]
        if len(row) == 6:
            for label, n, target in (row[:3], row[3:]):
                if label and n.isdigit():
                    key, name = label.split(maxsplit=1)
                    yield key, (name, int(n), float(target))


def task():
    rows = dict(source_rows())
    # One of two ordinary outpatient teams, plus the walk-in DR interface.
    subset = {"M01": ("consultation", 3), "M04": ("triage", 2.5),
              "M05": ("hall", 4), "M06": ("treatment", 3.2),
              "M08": ("office", 2.8), "M09": ("sterile_supply", 2.3),
              "M10": ("waste_handling", 2.3), "I01": ("imaging", 4.2),
              "I03": ("staff_support", 2.5), "I06": ("hall", 4), "I09": ("registration", 2.5)}
    schedule = []
    for key, (kind, short) in subset.items():
        name, count, target = rows[key]
        schedule.append(dict(key=key, group="内科" if key.startswith("M") else "影像", kind=kind,
                             name=name, count=count if kind=="consultation" else 1,
                             min_area=round(.88*target,2), area=target, max_area=round(1.12*target,2),
                             mindim=short))
    def ring(x,y,w,h):
        return dict(polygon=dict(exterior=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]))
    gates = [
        dict(id="main", point=[100,0], role="patient", primary=True),
        dict(id="side", point=[200,60], role="patient", groups=["影像"]),
        dict(id="team", point=[94,120], role="staff"),
        dict(id="clean", point=[45,120], role="logistics"),
        dict(id="return", point=[54,120], role="waste")]
    site = dict(units="m", boundary=ring(0,0,200,120), buildable_areas=[ring(50,35,100,54)],
                entrance_anchors=gates)
    def trip(key, gate, stops):
        return dict(id=key, gate=gate, role=next(a["role"] for a in gates if a["id"]==gate),
                    stops=[k if k=="@" else k+":01" for k in stops.split()])
    journeys = [trip("consult","main","@ M04 M05 M01 M06 @"),
                trip("refer","main","@ M05 M01 I09 I06 I01 M01 @"),
                trip("walkin","side","@ I09 I06 I01 @"),
                trip("team","team","@ M08 M06"),trip("control","team","@ I03 I01"),
                trip("supply","clean","@ M09"),trip("return","return","M10 @")]
    source = dict(file=SOURCE.name, sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                  scope="普通门诊内科一组含共用配套各一处，影像门诊一台DR、控制、登记、候检。非全层。",
                  assumptions="局部净面积±12%，短边为试验下限。用全层范围作局部可建域。东侧为影像步行次入口，北侧团队与洁污分口。非急诊转运。",
                  contacts="M08/M06工作门与患者另门源自任务书，控制室与DR工作门、两组接诊与候诊共墙为试验组织要求。",
                  local_rules=dict(work_doors=[["M08:01","M06:01"],["I03:01","I01:01"]],
                                   reception=[["M04:01","M05:01"],["I09:01","I06:01"]]))
    pairs = source["local_rules"]["work_doors"] + source["local_rules"]["reception"]
    project=normalize_context(dict(project=dict(layout_site=site), schedule=schedule,
                                   mode="detailed",source=source,required=pairs,journeys=journeys))["project"]
    c=compile_project(project)
    assert len(c["rooms"])==16
    nodes={e["id"]:"arrival_"+e["id"] for e in gates}
    topo=dict(nodes=[dict(id=nodes[e["id"]],role=e["role"]) for e in gates],
              groups={"内科":nodes["main"],"影像":nodes["side"]}, entrances=nodes,
              public_links=[[nodes["main"],nodes["side"]]], review=[],
              clinical_routes=[dict(waiting="M05:01",office="M08:01",
                  clinics=[k for k,r in c["rooms"].items() if r["kind"]=="consultation"],
                  mode="shared",level="must",basis="医护从受控后场接入诊疗分配空间，不穿越候诊。")])
    return project, c, topo


def save(name, data):
    path=HERE/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
