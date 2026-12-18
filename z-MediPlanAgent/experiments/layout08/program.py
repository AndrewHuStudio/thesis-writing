"""Paired commissions. No membership or geometries from annotated plans."""

from experiments.layout07bf.cases import job


def fifty():
    # 50 rooms + three waiting spaces. Include the dispensing interface and all three anchors.
    case = job("T")
    p = case["project"]
    p["joint_program"]["mandatory_halls"] = ["brief:waitB:1"]
    for r in case["brief"]["rooms"]:
        if r["id"] in {"clinicB", "clinicC"}:
            r["count"]["value"] = 3
        if r["id"] == "firstC":
            r["unit_net_m2"]["value"] = 20
    p["prohibited_transit"] = [
        f"brief:{r['id']}:{i + 1}"
        for r in case["brief"]["rooms"]
        if not r["id"].startswith("wait")
        for i in range(r["count"]["value"])
    ]
    case["brief"]["summary"] = "三入口构造委托，50 间房间与三个候诊厅，内科须经指定候诊厅。"
    return case
