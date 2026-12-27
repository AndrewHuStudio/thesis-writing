"""Acceptance checks run on archived handler results, no model calls or re-solving."""
from hashlib import sha256
import json
import sys

from record import HERE, OUT, save, read, events, checkpoint, result, regression
from inventory import inputs
from measure import summarize_inventory
from layout_engine.floor_check import passage_errors


def compare_strips():
    d = inputs(193)[1]
    data = read(OUT/"07/regions.json")
    raw = []
    for file in ("post_checks.json","protected_checks.json"):
        rejected = []
        total = 0
        for r,z in zip(data,read(OUT/"07"/file),strict=True):
            for k,v in z["regions"].items():
                if not v["actual"]:
                    continue
                total += 1
                plan = r["regions"][k]["plan"] | v["actual"]
                errors = passage_errors(plan,d["graph"],d["sizes"])
                assert len(errors) == len(v["below_short_after_posts"])
                if errors:
                    rejected.append(dict(turn=z["turn"],region=k,errors=errors))
        raw.append(dict(source=file,with_columns=total,rejected=rejected))
    assert len(raw[0]["rejected"])==12 and not raw[1]["rejected"]
    return raw


def verify():
    raw = compare_strips()
    for n in (46,80,193):
        base = result("before",n)
        end = result("final",n)
        assert all(end[k]==base[k] for k in ("seed","input_sha256","model","topology"))
        print(n,end["full_floor_status"])
    a = events(read(OUT/"final/193.json")["study"])
    b = events(read(OUT/"07/193.json")["study"])
    for x,y in zip(a,b,strict=True):
        def local(e):
            return {s["region"]:s["witness"].get("boxes") for s in e["position"]["partition"]["local"]}
        assert local(x)==local(y)
    checkpoint("09","before","verified",
        "局部返修和重排后原坐标记录可能丢失。放行前按最终实柱坐标重测同一连续直带，候选精修及接面调整也复核。",
        ["layout_engine/floor_check.py","layout_engine/layer_search.py","layout_engine/joint_search.py"],
        ["相同坐标下，未保护的20份试柱中12份有直带冲突，末端复核全部识别。保护后有柱的19份均通过，另1份无柱解。",
         "三档正式处理函数已复跑，固定输入指纹一致。193 房两轮各11个区域的坐标或缺失状态与第07轮逐项相同。",
         "104项回归，103通过。test_courtyard_bridge.py 的推理替身不接收 package 参数，冻结范围未修改。"],
        "整层缺少可用坐标；需单独解决区域接口与全楼公共骨架的联合可行性。",
        extra=(dict(unprotected_recheck=raw[0]),dict(protected_recheck=raw[1])),
        images=("images/08-pre.png","images/08-post.png"),
        notes="verified 仅指离线直带复核和拦截能力。图沿用08的同一实测对，未生成新整层。")
    regression()


def inventory_checks():
    for n in (46,80,193):
        for label in ("before","final"):
            f = OUT/label/f"{n}-inventory.json"
            if not f.exists():
                continue
            obj = summarize_inventory(*inputs(n),read(f))
            assert not obj["recheck_failures"]
            save(f.with_name(f"{n}-local-review.json"),obj)
            print(label,n,obj["verified_variants"],obj["covered_input_rooms"])


def frontage(label, n):
    """Necessary interior opening overlap only. Gates are extra, never counted as rooms."""
    stats = []
    for e in events(read(OUT/label/f"{n}.json")["study"]):
        part = e["position"]["partition"]
        trial = part["joint_macro"]["capacity_refinement"]
        rows = {}
        for k, r in trial.get("hint", {}).items():
            if len(r) != 4:
                continue
            neighbours = {}
            for edge in part["port_compatibility"]["edges"]:
                if k not in (edge["a"],edge["b"]) or edge["kind"] == "interface":
                    continue
                other = edge["b"] if edge["a"]==k else edge["a"]
                neighbours[other] = max(neighbours.get(other,0),edge["required_dm"])
            need = sum(neighbours.values())
            w,h = r[2]-r[0], r[3]-r[1]
            rows[k] = dict(neighbours=len(neighbours), minimum_m=need/10, perimeter_m=(w+h)/5,
                           width_m=w/10, height_m=h/10, deficient=need>2*(w+h))
        stats.append(rows)
    return stats


def receiver_check():
    pair = []
    for label in ("final","10"):
        extra = {}
        for n in (46,80,193):
            rows = frontage(label,n)
            fail = sum(x["deficient"] for r in rows for x in r.values())
            key = {46:"staffN",80:"BK_STAFF",193:"staff_node"}[n]
            extra[str(n)] = dict(deficient=fail, first_staff_hint=rows[0][key],
                                  total=sum(map(len,rows)))
            save(OUT/label/f"{n}-frontage.json",rows)
            print(label,n,extra[str(n)],result(label,n)["full_floor_status"])
        pair.append(dict(interior_frontage=extra))
    for n in (46,80,193):
        left = events(read(OUT/"final"/f"{n}.json")["study"])
        right = events(read(OUT/"10"/f"{n}.json")["study"])
        for a,b in zip(left,right,strict=True):
            assert a["options"] == b["options"]
            def poses(event):
                part = event["position"]["partition"]
                return [v["witness"].get("boxes") for v in part["local"]]
            assert poses(a)==poses(b)
        assert pair[0]["interior_frontage"][str(n)]["deficient"] > 0
        assert pair[1]["interior_frontage"][str(n)]["deficient"] == 0
    checkpoint("10","final","verified",
        "公共通道的初始长宽只参考面积和粗格比例。46房医护通道9个室内邻居至少要16.2m共边，提示周长仅14.8m。"
        "按实际相邻房间、门洞、外门侧向余量和墙端伸出估算可接数量，仅修正不够的尺寸提示。",
        ["layout_engine/capacity_refinement.py"],
        ["同种子复跑46、80、193房。逐轮核对入口输入、原有候选与各局部实际坐标。",
         "最小例先复现48×26分米提示，修复后通过。另测同墙多门与尺寸不足时回退。"],
        "初始可用墙长不代表真实相对位置可行。需要把各侧实际接入区间与入口、房组姿态共同求解。",
        extra=pair,notes="verified 只指软尺寸提示的室内共边总长必要条件。无可交付新整层，尺寸提示不出图。")


def files():
    root = HERE.parents[1]
    edited = []
    for f in sorted((OUT/"before/source").glob("*.py")):
        current = root/"layout_engine"/f.name
        if not f.read_bytes()==current.read_bytes():
            edited.append(current)
    edited.extend(sorted((root/"tests").glob("test_capacity_*.py")))
    edited.extend(sorted(HERE.glob("*.py")))
    data = {}
    for f in edited:
        text = f.read_text(encoding="utf-8-sig")
        compile(text,str(f),"exec")
        lines = len(text.splitlines())
        assert lines<600,(f,lines)
        data[f.relative_to(root).as_posix()] = dict(lines=lines,sha256=sha256(f.read_bytes()).hexdigest())
    save(OUT/"source-checks.json",data)
    print("Source files",len(data),max(q["lines"]for q in data.values()))
    from PIL import Image
    for i in range(1,11):
        c = read(HERE/f"checkpoints/{i:02}.json")
        assert c["status"] in ("verified","blocked","failed")
        for name in ("image_before","image_after"):
            if c[name]:
                with Image.open(HERE/c[name]) as im:
                    im.verify()
    for file in (HERE/"images").glob("*.png"):
        with Image.open(file) as im:
            im.verify()
    print("All checkpoints and image paths checked.")


if __name__=="__main__":
    verify()
    inventory_checks()
    receiver_check()
    files()
