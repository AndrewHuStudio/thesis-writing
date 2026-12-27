"""Read whole-floor receipts separately from local solves and readback regressions."""
import json
from collections import Counter
from pathlib import Path

from replay import HERE, OUT, save, digest
from inventory import inputs
from measure import summarize
from render import draw

IMAGES = HERE / "images"
IMAGES.mkdir(exist_ok=True)


def read(path):
    return json.loads(path.read_bytes())


def events(s):
    if "geometry_trial" in s:
        return s["geometry_trial"]["search"]["events"]
    return [e for v in s["search"] for e in v["solver"]["events"]]


def result(label,n):
    f = OUT / label / f"{n}.json"
    r = read(f)
    s = r["study"]
    a = events(s)
    partitions = [e["position"].get("partition",{}) for e in a]
    macro = [p.get("joint_macro",{}) for p in partitions]
    refinements = [m.get("capacity_refinement",m) for m in macro]
    caps = [z.get("capacity",{}) for z in refinements]
    details = [event for z in refinements for event in z.get("events",[])]
    return r["metadata"] | dict(
        output=f.relative_to(HERE.parents[1]).as_posix(),
        full_floor_status=dict(Counter(e["position"]["status"] for e in a)),
        conditional_trials=sum(e["stage"]=="conditional_capacity_windows" for e in details),
        metric_trials=sum(e["stage"]=="unrestricted_metric" for e in details),
        geometry_attempts_with_boxes=sum("boxes" in e["position"] for e in a),
        capacity_verified=sum("assigned" in c for c in caps),
        coarse_deterministic=[round(c.get("deterministic",0),4) for c in caps],
        local_regions=[p.get("verified_regions",0) for p in partitions],
        all_units_with_multiple_choices=[sum(len(i)>1 for i in e["options"].values()) for e in a],
        metric_statuses=[e["witness"]["status"] for e in details])


def checkpoint(num, before, status, cause, modules, tests, next_problem, *, images=(None,None),
               extra=(None,None), notes=None):
    metrics = []
    for label, other in zip((before,num),extra):
        rows = {str(n):result(label,n) for n in (46,80,193) if (OUT/label/f"{n}.json").exists()}
        metrics.append(rows | (other or {}))
    for k in ("46","80","193"):
        if k in metrics[1]:
            assert all(metrics[0][k][tag]==metrics[1][k][tag] for tag in
                       ("input_sha256","seed","model","topology"))
    obj = dict(status=status,root_cause=cause,module=modules,before_metrics=metrics[0],
               after_metrics=metrics[1],tests=tests,image_before=images[0],image_after=images[1],
               next_problem=next_problem,scope=notes)
    save(HERE / "checkpoints" / (num+".json"),obj)


def regression():
    base = HERE.parent / "local-prior-v11"
    d = read(base/"phase1_seed43/contract.json")["compiled"]
    p,_ = inputs(46)
    rows = [summarize(p,d,r["plan"]) for r in read(base/"zero_final_audit.json")]
    assert len(rows)==5 and all(not r["review_errors"] and not r["missing_rooms"] for r in rows)
    save(OUT/"v11-readback.json",rows)
    plan = read(base/"representative.json")["plan"]
    draw(plan,d["graph"],IMAGES/"46-hall.png","46 房  ·  中心厅回归   /   既有 v11")
    print("v11",len(rows),[r["shell_m2"] for r in rows])


def first():
    checkpoint("01","before","verified",
        "粗网格不是米制边界。网格不足会直接返回。冲突过多时粗分配展开全场布尔变量，预求解耗尽整层预算，带冲突的近似划分还会锁死接触窗口。",
        ["layout_engine/site_capacity.py","layout_engine/capacity_refinement.py"],
        ["test_two_units_can_share_a_single_reference_bay: CAPACITY_GRID_TOO_COARSE → 3 空间和 3 处开口",
         "test_capacity_metric_handoff、test_site_capacity、test_partitioned_floor 共 11 项通过",
         "193 房正式处理函数：原整层坐标搜索 0 轮，修后执行 2 轮。两轮均 UNKNOWN。"],
        "不同单元按同一序号截断，193 房只有两轮，每轮每个单元仅一种形状。",
        notes="verified 仅指恢复米制求解机会，未通过整层。无整层坐标，图字段留空。")


if __name__=="__main__":
    first()
    regression()
