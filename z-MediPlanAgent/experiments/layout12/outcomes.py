"""Read-only cross-case measurements after the frozen trials and supplementary drawing book."""

import csv
from collections import Counter, defaultdict
from math import log
from statistics import mean, median

import pymupdf as pdf

from tools.layout12.predict import LEVELS
from tools.layout12.review_routes import TRANSIT

from .bench import OUT, dump, read
from .draw import sheet
from .plate import DOC


def package():
    studies = [
        ("local/revision", "Base +1", "内科库房扩大一平方米", "仅改变库房外墙位置，其他房间边界保持原位。"),
        (
            "retry/blind-B12/trial06",
            "B12",
            "保留绿地两侧的科室",
            "原盲测七次均未放置。追加第六次才得到本图，主街把两侧科室连在一起。",
        ),
        (
            "retry/heldout-S05/trial20",
            "S05",
            "入口偏在一端的长街",
            "原留出测试失败。追加第二十次生成，普通往返中位超过 200 m。",
        ),
        (
            "review/live-first",
            "Live",
            "真实委托的首次退回",
            "后场靠工作廊联系，16 条医护路线穿过候诊，洁物与污物共线约 19 m。",
        ),
        (
            "workstudy/live/wing",
            "Wing",
            "两端补充医护侧廊",
            "同题脚本试验。穿候诊减少两条，原有五间临外墙诊室全部失去外墙。",
        ),
        (
            "return02/live",
            "Two doors",
            "暂存间前后双门",
            "脚本试验。两扇门仍允许经工作廊外运，增加一带回收通道仍有 18.18 m 共线。",
        ),
        (
            "return04/live",
            "Transfer",
            "回收通道与工作廊分设",
            "脚本试验。前侧只设交接窗，后侧由回收通道运出。未验证投放、推车及感控条件。",
        ),
        (
            "return04/Special",
            "Special",
            "回收通道服务四个组团",
            "脚本试验。六个外门分别接入前后场，通道面积随之增加。",
        ),
        (
            "return04/Mixed",
            "Mixed",
            "退界失败的回收通道",
            "拒收试案。原地加设通道后越出可建范围，必须重排体量。",
        ),
    ]
    out = []
    with pdf.open() as doc:
        for i, (name, code, title, note) in enumerate(studies, 1):
            f = read(OUT / (name + ".json"))
            plan = f.get("plan", f)
            sheet(doc, plan, code=code, title=title, tag="补充试验    /    不计入冻结成绩", note=note)
            out.append({"page": i, "path": name, "title": title, "digest": plan["digest"]})
        doc.set_toc([[1, v["title"], v["page"]] for v in out])
        doc.subset_fonts()
        doc.save(DOC / "Studies.pdf", deflate=True, garbage=4)
    with pdf.open(DOC / "Studies.pdf") as doc:
        for page, record in zip(doc, out, strict=True):
            record["paths"] = len(page.get_drawings())
            if not record["paths"] or record["title"] not in page.get_text():
                raise ValueError("Sheet not legible")
    dump(OUT / "plates/Studies.json", out)


def properties(plan):
    cells = [r for r in plan["rooms"] if r["kind"] not in TRANSIT]
    scale = median(r["net"] for r in cells if LEVELS.get(r["kind"], "room") == "room")
    area, aspect = defaultdict(list), defaultdict(list)
    for r in cells:
        k = r["kind"]
        area[k].append(r["net"] / scale)
        x, y, u, v = r["clear"]
        faces = []
        for d in plan["doors"]:
            if d["spaces"][0] != r["id"] or d["kind"] == "window" or d["role"] != "all":
                continue
            a, b = d["segment"]
            faces.append((u - x) / (v - y) if a[0] == b[0] else (v - y) / (u - x))
        if faces:
            aspect[k].append(median(faces))
    return {f: {k: median(v) for k, v in parts.items()} for f, parts in (("area", area), ("aspect", aspect))}


def comparisons():
    s = read(OUT / "measure/summary.json")
    actual = read(OUT / "survey/holdout.json")["test"]
    output = {}
    pairs = {}
    for name in s["batches"]["off"]["cases"]:
        fits = {b: properties(read(OUT / f"runs/{b}/{name}/r01.json")) for b in ("open", "off")}
        pairs[name] = {}
        for k in ("area", "aspect"):
            keep = [v for v in actual[k]["rows"] if all(v["kind"] in g[k] for g in fits.values())]
            pairs[name][k] = {"n": len(keep), "plans": len({x["id"] for x in keep})}
            pairs[name][k].update(
                {b: mean(abs(log(val[k][v["kind"]] / v["actual"])) for v in keep) for b, val in fits.items()}
            )
    for f in ("area", "aspect"):
        rows = [r[f] for r in pairs.values()]
        output[f] = {b: mean(v[b] for v in rows) for b in ("open", "off")}
        output[f]["improved"] = sum(v["open"] < v["off"] for v in rows)
    matched = [r for b in ("historic", "heldout") for r in s["batches"][b]["cases"].values() if r["ranked"]]
    metrics = {}
    for k in matched[0]["old"]["metrics"]:
        nums = [(r["old"]["metrics"].get(k), r["ranked"][0]["metrics"].get(k)) for r in matched]
        valid = [(x, y) for x, y in nums if isinstance(x, (int, float)) and isinstance(y, (int, float))]
        if valid:
            metrics[k] = {
                "n": len(valid),
                "before": median(x for x, _ in valid),
                "after": median(y for _, y in valid),
                "delta": median(y - x for x, y in valid),
                "down": sum(y < x for x, y in valid),
                "up": sum(y > x for x, y in valid),
            }
    totals = {}
    for b, group in s["batches"].items():
        rows = [r["ranked"][0]["metrics"] for k, r in group["cases"].items() if r["ranked"] and k != "Resize"]
        totals[b] = {
            k: sum(r[k] or 0 for r in rows)
            for k in (
                "rooms",
                "clinics",
                "area_15_18",
                "lobby_usable",
                "stations",
                "open_stations",
                "staff_wait",
                "staff_count",
                "waste_public",
                "waste_count",
                "exposed",
                "patient_entries",
            )
        }
        counts = Counter()
        for k, r in group["cases"].items():
            if r["ranked"] and k != "Resize":
                p = read(OUT / f"runs/{b}/{k}/r01.json")
                counts.update(round(v["net"], 2) for v in p["rooms"] if v["kind"] not in TRANSIT)
        totals[b]["common"] = counts.most_common(5)
    dump(
        OUT / "measure/post.json", {"paired": metrics, "totals": totals, "holdout": output, "by_case": pairs}
    )
    print(output, totals["open"]["common"], totals["off"]["common"])


def details():
    records = []
    for k, r in read(OUT / "workstudy/comparison.json").items():
        for scheme, values in r.items():
            records.append({"study": "workstudy", "case": k, "scheme": scheme, **values})
    for stage in ("return01", "return02", "return03", "return04"):
        for k, r in read(OUT / stage / "summary.json").items():
            if "error" in r or "errors" in r:
                records.append({"study": stage, "case": k, "scheme": "rejected", **r})
            else:
                for i, role in enumerate(("original", "candidate")):
                    records.append(
                        {"study": stage, "case": k, "scheme": role, **{f: v[i] for f, v in r.items()}}
                    )
    fields = list(dict.fromkeys(k for r in records for k in r))
    with (DOC / "supplement.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    comparisons()
    details()
    package()
