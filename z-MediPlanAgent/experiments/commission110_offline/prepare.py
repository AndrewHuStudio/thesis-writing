"""Rebuild a research-only commission from verified local semantic records."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HASHES = {
    "p-平面标注与数据处理/annotation-qa-v1-20261225/integrated/110/integrated.json":
        "852ea01032681d69ff30626afbfa197b0dfcfe9666c4cfc29e84c7d32acc57f0",
    "z-MediPlanAgent/workspace/acceptance/analyst-external-110-1227/input.json":
        "f63151774cff9e35cbf008a0b94acf555e791b12b37beffd4e26e987fed11f2f",
    "z-MediPlanAgent/workspace/acceptance/analyst-external-110-1227/analyst.json":
        "6836ef74e9a79df11c362dd3fbc000bc57a938d1945e2b22baaacdb1fb8138cf",
    "z-MediPlanAgent/workspace/acceptance/topology-110-local-1227/scope.json":
        "29c9f60bcd78cc4ab41949c3d15302e7408fbff19cc9c4618209403568692d8d",
}


def verified():
    for path, digest in HASHES.items():
        raw = (ROOT / path).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(path)
        yield json.loads(raw)


GROUPS = {
    "public": "交通核 公共楼梯及电梯 前室 门诊大厅 卫生间 咖啡吧 宣传展示通廊 挂号、收费",
    "staff": "办公楼梯 办公电梯组 办公门厅 医护更衣 医护电梯厅",
    "dental": "医护办公 牙科诊室 牙科诊疗通道 候诊与健康宣教区 口腔综合治疗与儿童诊疗区",
    "diagnostic": "口腔影像室",
    "surgery": "口腔种植/外科手术室",
    "instrument": "口腔器械消毒供应室 库房",
    "dispensing": "药房",
    "support": "弱电监控室 消控中心 收发室",
}
# Preliminary net m² and short side m by service, without tracing the plan.
BANDS = {
    "前室": (9, 15, 24, 2.7), "口腔种植/外科手术室": (36, 48, 68, 5),
    "咖啡吧": (12, 22, 36, 3), "宣传展示通廊": (24, 42, 84, 3),
    "弱电监控室": (10, 16, 24, 2.8), "消控中心": (20, 30, 45, 4),
    "牙科诊疗通道": (42, 72, 125, 3), "门诊大厅": (65, 95, 155, 6),
    "候诊与健康宣教区": (45, 75, 110, 5), "口腔器械消毒供应室": (42, 60, 90, 5),
    "口腔综合治疗与儿童诊疗区": (42, 62, 98, 5), "口腔影像室": (22, 34, 50, 4),
}


def make():
    integrated, initial, analyst, scope = verified()
    semantics = [r["baseline_semantics"] for r in integrated["rooms"]]
    observed = Counter((r["raw"]["name"], r["type"], r["level"])
                       for r in semantics if r["known"] == "confirmed")
    assert sum(observed.values()) == 35 and len(semantics) == 40
    assert Counter(k[0] for k in observed.elements()) == initial["payload"]["已定功能及数量"]
    assert scope["analyst_sha256"] == list(HASHES.values())[2]
    receipt = analyst["receipt"]["receipt"]
    assert receipt["ok"]
    inferred = {f["conclusion"].split("｜")[0]: f for f in receipt["data"]["findings"]}
    assert len(inferred) == 5 and all(f["status"] == "inferred" for f in inferred.values())
    groups = {n: g for g, names in GROUPS.items() for n in names.split()}
    rows = []
    for key, name, _, kind, level in scope["schedule"]:
        if key in inferred:
            assert inferred[key]["conclusion"] == key + "｜" + name
        else:
            observed[name, kind, level] -= 1
        row = dict(key=key, name=name, kind=kind, level=level, count=1, group=groups[name])
        if name in BANDS:
            row.update(zip(("min_area", "area", "max_area", "mindim"), BANDS[name]))
        if kind == "toilet":
            row["patient_access"] = True
        rows.append(row)
    assert not any(observed.values()) and len({r["key"] for r in rows}) == len(rows) == 40
    ids = {r["name"]: r["key"] + ":01" for r in rows if r["kind"] != "consultation"}
    clinics = [r["key"] + ":01" for r in rows if r["kind"] == "consultation"]
    assert len(clinics) == 15
    site = dict(units="m", boundary=dict(polygon=dict(exterior=[[0,0],[76,0],[76,58],[0,58]])),
                buildable_areas=[dict(polygon=dict(exterior=[[7,7],[69,7],[69,51],[7,51]]))],
                entrance_anchors=[
                    dict(id="arrival", role="patient", primary=True, point=[0,26]),
                    dict(id="personnel", role="staff", point=[46,58]),
                    dict(id="goods", role="logistics", point=[76,39]),
                    dict(id="return", role="waste", point=[76,10])])
    source = dict(scope="仅离线研究模拟。35项标注按名称、类型和层级核对。编号非原图对应。五项用途沿用既有推断，类型层级取模拟清单。",
                  hashes=HASHES, analyst=analyst["model"], inferred=inferred,
                  assumptions="一项一室。虚拟76×58m地块四周退7m，西侧公共道路、北侧职工道路、东侧洁送与污运分口。点为红线接驳，非门位。分组、权限、行程、净面积带及短边为模拟，其余尺寸用正式策划原型。均未专业核准。",
                  blocking_conditions=[
                      "办公组和医护办公仅职工，患者不得进入。前室、展示通廊、咖啡吧、诊疗通道对公众开放。",
                      "药房向患者发药仅经窗口，人员与补给从受限侧进入。",
                      "全部诊室及手术与供消分洁送污回。洁品仅传递窗交接，污区仅限后勤，污物流向独立出口。禁止人员门替代。",
                      "手术患者经受控缓冲进入，洁污双交接，禁止借道。影像独立防护操作，儿童陪同与治疗分区、分时，均禁借道。",
                      "未验证全部专项条件前，任何编译或局部求解均不得视作满足委托。"])
    journeys = [dict(id="visit-" + k, gate="arrival", role="patient",
                     stops=["@", ids["门诊大厅"], ids["挂号、收费"], ids["候诊与健康宣教区"],
                            ids["牙科诊疗通道"], k]) for k in clinics]
    flows = [dict(role="staff", origin=ids["医护办公"], destination=k, controlled=True,
                  basis="研究假设，办公至各诊室需受控路径") for k in clinics]
    flows += [dict(role="logistics", origin="@goods", destination=ids[n], controlled=True,
                   basis="研究假设，独立补给到受限接收端，不代表洁品传递窗")
              for n in ["库房","口腔器械消毒供应室","药房"]]
    return dict(version="commission/1", mode="detailed", source=source, project=dict(layout_site=site),
                schedule=rows, journeys=journeys,
                circulation=dict(basis="离线模拟。另须满足source.blocking_conditions与五项推断全文。",
                                 requirements=flows, limits=dict(primary=dict(clear=4, minimum=38),
                                 patient=dict(clear=3, minimum=0), staff=dict(clear=2.1, minimum=0),
                                 logistics=dict(clear=2.4, minimum=0), waste=dict(clear=2.4, minimum=0))))


if __name__ == "__main__":
    path = HERE / "commission.json"
    with path.open("x", encoding="utf8") as file:
        json.dump(make(), file, ensure_ascii=False, indent=2)
