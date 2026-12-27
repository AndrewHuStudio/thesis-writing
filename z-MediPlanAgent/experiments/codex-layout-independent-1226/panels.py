"""Freeze the paired post audit. No real global pass is inferred from branch results."""
from collections import Counter
from compare import read, OUT, IMAGES, draw, inputs, regional, checkpoint
from replay import HERE, save


def panels(label, key, protected, filename, title, turn=0):
    p,d = inputs(193)
    g = d["graph"]
    source = read(OUT/label/"regions.json")[turn]["regions"][key]
    post_file = "protected_checks.json" if protected else "post_checks.json"
    result = read(OUT/label/post_file)[turn]["regions"][key]
    a = source["audit"]
    assert a["pose_id"]==result["pose_id"]
    plan = source["plan"] | result["actual"]
    assert len(plan["doors"])==a["verified_cuts"] and not a["missing_members"]
    nodes = {k:v | dict(name="诊廊") if v["kind"]=="traffic" and v["name"]==k else v
             for k,v in g["nodes"].items()}
    for k in plan["boxes"]:
        service = p["rooms"].get(k,{}).get("service")
        if service and service in title:
            name = nodes[k]["name"].removeprefix(service)
            if name:
                nodes[k] = nodes[k] | dict(name=name)
    draw(plan,g | dict(nodes=nodes),IMAGES/filename,title)
    return dict(rooms=a["room_count"],room_ids=a["rooms"],openings=a["verified_cuts"],
        void_m2=a["unassigned_m2"],holes=a["axis_holes"],shape_id=a["shape_id"],
        form=a["form"]["multi_room_hosts"],roles=a["role_access"]["required"],
        unreachable=a["role_access"]["missing"], **{k:result.get(k) for k in
            ("net_m2","count","bay_count","max_bay_m","min_strip_m","min_waiting_after_seats_m",
             "area_violations","door_hits","room_absolute_deviation_m2","errors")})


def summary(label,name):
    rows = read(OUT/label/"regions.json")
    data = read(OUT/label/name)
    out = []
    for raw, support in zip(rows,data):
        regions = [v["audit"] for v in raw["regions"].values() if v["admitted"]]
        posts = [v for v in support["regions"].values() if v["admitted"]]
        passes = [z for z in posts if z["status"]=="local_posts_checked" and not z["original_region_errors"]]
        out.append(dict(poses=len(regions), distinct_shapes=len({v["shape_id"] for v in regions}),
                    locally_checked=len(passes),post_status=dict(Counter(z["status"]for z in posts)),
                    accepted_and_zero_recess=sum(z["status"]=="local_posts_checked"
                        and a["unassigned_m2"]==0 and not a["errors"] for a,z in zip(regions,posts)),
                    holes=sum(z["axis_holes"] for z in regions),
                    recess_m2=round(sum(z["unassigned_m2"] for z in regions),3)))
    return out


def eighth():
    pictures = []
    audits = []
    for protect,tag,title in [(False,"pre","留带前"),(True,"post","留带后")]:
        file = f"08-{tag}.png"
        pictures.append("images/"+file)
        m = panels("07","region/11",protect,file,"耳鼻喉科局部 · "+title)
        support = "protected_checks.json" if protect else "post_checks.json"
        audits.append(dict(offline=summary("07",support),ear_nose_throat=m,
                           source="workspace/acceptance/"+HERE.name+"/07/"+support))
    assert audits[0]["ear_nose_throat"]["shape_id"]==audits[1]["ear_nose_throat"]["shape_id"]
    assert audits[0]["ear_nose_throat"]["min_strip_m"]<3<=audits[1]["ear_nose_throat"]["min_strip_m"]
    checkpoint("08","07","verified","原试柱避开门洞，却只优化柱偏移，允许端墙柱切断净宽。现同时选择每个通行空间的连续直带和墙柱。",
        ["layout_engine/post_grid.py","layout_engine/floor_check.py","layout_engine/concept_grid.py"],
        ["同一 193 房第 07 轮的真实局部坐标、开口、种子和参考网格，离线逐一试柱。",
         "test_end_posts_leave_a_shared_three_metre_band 原最窄 1.42m；引入同一通行带后达到 3m。"],
        "整层仍无坐标，未到整层柱网实测。次轮一个局部未得满足通行带的柱网。",
        images=pictures,extra=audits,notes="只验证同一坐标上的试柱能力。19/20 个区域通过独立柱位与净宽复核，未验证整层。")
    print(audits[0]["offline"],audits[1]["offline"])


def deliver():
    out = {}
    for label,tag in (("before","前"),("07","后")):
        panel = panels(label,"region/11",label=="07","193-"+label+".png","193 房 · 耳鼻喉科局部 · 修复"+tag)
        out[label] = dict(ear_nose_throat=panel,statistics=summary(label,
                          "protected_checks.json" if label=="07" else "post_checks.json"))
    assert out["before"]["ear_nose_throat"]["room_ids"] == out["07"]["ear_nose_throat"]["room_ids"]
    out["07"]["medicine"] = panels("07","region/15",True,"193-medicine.png","193 房 · 内科局部 · 修复后")
    save(OUT/"image_metrics.json",out)
    print(out["07"]["ear_nose_throat"])


if __name__=="__main__":
    regional("before")
    eighth()
    deliver()
