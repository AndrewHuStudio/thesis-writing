from hashlib import sha256
import json
from .prepare import HERE, make
from tools.commission_contract import normalize_context, compile_project


def inputs():
    file = HERE / "commission.json"
    data = json.loads(file.read_bytes())
    assert data == make()
    project = normalize_context(data)["project"]
    contract = compile_project(project)
    assert len(contract["rooms"]) == 40 and not contract["geometry_only"]
    assert all(0 < r["min_area"] <= r["area"] <= r["max_area"] and r["mindim"] > 0
               for r in contract["rooms"].values())
    return file, project, contract


if __name__ == "__main__":
    file, _, contract = inputs()
    index = dict(version="commission/1 detailed", file=file.name, sha256=sha256(file.read_bytes()).hexdigest(),
                 contract_sha256=contract["source_contract_sha256"],
                 accepted="仅结构编译通过。35项确认语义和5项推断已核原件，40项尺寸齐全。非专业审批。",
                 simulated=["/schedule (key + :01 即实例号，含kind、group，缺省尺度由compile_project补齐)",
                            "/project/layout_site", "/project/layout_site/entrance_anchors",
                            "/journeys", "/circulation", "/source/assumptions"],
                 basis=["/source/hashes", "/source/inferred", "/source/blocking_conditions"],
                 unresolved="办公组禁患者与自动义务冲突，公共通廊权限不足，手术受控患者、缓冲与洁污双交接、供消传递窗、污回及药窗均未完整表达，专项条件仍阻塞。",
                 topology=None, use="只供局部容量、尺寸、柱跨冲突诊断。禁止用接驳点充当门位或从组团推导固定构形。")
    print(index)
    (HERE / "handoff.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf8")
