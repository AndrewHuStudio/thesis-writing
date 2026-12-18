"""Publish the final edition, including rejected drawings and unplaced requests.

The frozen solver and its plotting modules stay unchanged. Rejected studies
and sites without a building have separate records and never enter CAD.
"""

import argparse
import json
from hashlib import sha256

import pymupdf as pdf
from shapely.geometry import Polygon

from experiments.layout10.draw import BASE, GREY, INK, PALE, SEA, View
from tools.layout_geometry.audit import fingerprint

from . import plate
from .draw import _site_shape, bar, heading, north, sheet
from .draw_symbols import ROLES


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def failure_inputs(folder):
    directory = plate.HOME / folder
    request = plate.read(directory / "request.json")
    journal = plate.read(directory / "journal.json")
    outcome = plate.read(directory / "result.json")
    if outcome["ok"] or len(journal) != 7 or outcome["passed"]:
        raise ValueError(f"Not an unplaced case: {folder}")
    for attempt in journal:
        attempts = attempt["params"]["fit_failures"]
        if attempt["digest"] or not attempts or any(code != "site" for _, code in attempts):
            raise ValueError(f"Unexpected failure type: {folder}")
    hashes = {file: digest(directory / file) for file in ("request.json", "journal.json", "result.json")}
    return request, {"folder": folder, "files": hashes, "attempts": len(journal)}


def conditions(g, x, request, scale):
    """Use identical world scale for both unplaced sites, with north up."""
    p = request["project"]
    site = p["layout_site"]
    boundary = site["boundary"]["polygon"]
    a, b, u, v = Polygon(boundary["exterior"]).bounds
    frame = (x, 207, x + 776, 870)
    f = View((a, b, u, v), frame)
    f.s = scale
    f.x = x + 388 - (a + u) * scale / 2
    f.y = 538.5 + (b + v) * scale / 2
    _site_shape(g, f, boundary, "BB795D", "FFF5F0", 1.6)
    for area in site["buildable_areas"]:
        _site_shape(g, f, area["polygon"], "54826A", "E2EFE6")
    types = {"core": ("固定核", "C6B298"), "court": ("庭院", "A4C98B"), "landscape": ("绿地", "C2DB9C")}
    for obstacle in p["fixed_objects"]:
        label, fill = types[obstacle["kind"]]
        polygon = obstacle["polygon"]
        _site_shape(g, f, polygon, "667C6A", fill, 1.25)
        tx, ty = f(Polygon(polygon["exterior"]).representative_point().coords[0])
        g.text(tx, ty + 5, label, 15, INK, True, 0.5)
    for anchor in site["entrance_anchors"]:
        label, color = ROLES[anchor["role"]]
        if anchor["role"] == "patient":
            label = "患者主入口" if anchor.get("primary") else "患者次入口"
        if anchor.get("groups"):
            label = "、".join(anchor["groups"])
        tx, ty = f(anchor["point"])
        g.dot((tx, ty), 6.8, color)
        g.dot((tx, ty), 4.2, BASE)
        px, py = anchor["point"]
        if py in (b, v) or a < px < u:
            g.text(tx, ty + (26 if py < (b + v) / 2 else -14), label, 15, color, True, 0.5)
        else:
            g.text(tx + (13 if px == a else -13), ty + 5, label, 15, color, True, 0 if px == a else 1)
    depts = request["departments"]
    g.text(x, 144, request["id"] + "    /    " + "、".join(depts), 21, SEA, True, limit=770)
    g.text(x, 179, f"{sum(depts.values())} 间诊室，{len(site['entrance_anchors'])} 个必选接近点", 16, GREY)
    g.line((x, 892), (x + 776, 892), PALE)
    g.text(x, 934, "七次场地适配均失败，未生成平面。", 20, INK, True)
    g.text(x, 968, "红线为场地边界，浅绿色为可建区。空心圆为接近点，文字标明服务对象。", 15, GREY)
    bar(g, f, x, 1028)
    north(g, f, x + 740, 1018)


def sites(doc, row):
    g = heading(doc, "独立盲测    /    场地条件，未生成建筑", row["title"], row["code"], row["note"])
    data = []
    scale = 4.35
    for x, folder in zip((40, 896), row["sources"], strict=True):
        request, record = failure_inputs(folder)
        conditions(g, x, request, scale)
        data.append(record)
    g.line((860, 120), (860, 1030), PALE)
    g.finish()
    return {
        "code": row["code"],
        "page": len(doc),
        "view": row["kind"],
        "passed": False,
        "points_per_m": scale,
        "sites": data,
    }


def returned(doc, row):
    path = plate.HOME / row["source"]
    p = plate.read(path)
    public = plate.HOME / "review/live-public.json"
    reviews = plate.read(public)["followup"]["review"]
    (checked,) = [item for item in reviews if item["selected"] == fingerprint(p)]
    if checked["verdict"] != "revise":
        raise ValueError("The depicted geometry was not returned by the reviewer")
    for key in ("staff_wait", "patient_m", "clean_soiled_overlap_m"):
        if checked["metrics"][key] != p["metrics"][key]:
            raise ValueError(f"Reviewer disagrees on {key}")
    sheet(doc, p, **{k: row[k] for k in ("code", "title", "tag", "note")})
    return {
        "code": row["code"],
        "page": len(doc),
        "view": row["kind"],
        "passed": False,
        "source": row["source"],
        "sha256": digest(path),
        "digest": p["digest"],
        "verdict": checked["verdict"],
        "selected": checked["selected"],
        "review_sha256": digest(public),
    }


def main_book(rows):
    name = "Layout12"
    records = []
    with pdf.open() as doc:
        for row in rows:
            custom = {"failed_sites": sites, "returned": returned}
            maker = custom.get(row.get("kind"), plate.issue)
            records.append(maker(doc, row))
        doc.set_metadata({"title": "MediPlan 12    /    " + plate.TITLES[name], "author": "MediPlan"})
        doc.set_toc([[1, row["code"] + "    " + row["title"], i] for i, row in enumerate(rows, 1)])
        before = [(p.get_text(), plate.preview(p)[1]) for p in doc]
        doc.subset_fonts()
        stage = plate.OUT / f"{name}.pdf"
        doc.save(stage, garbage=4, deflate=True)
    record = plate.proof(stage, records, before)
    target = plate.DOC / stage.name
    target.write_bytes(stage.read_bytes())
    if digest(target) != record["sha256"]:
        raise ValueError("Main book copy mismatch")
    (plate.OUT / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
    print(target, len(rows), "pages", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("volumes", nargs="*", default=[*plate.TITLES, "CAD"])
    args = parser.parse_args()
    selection = plate.read(plate.OUT / "selection.json")
    for volume in args.volumes:
        if volume == "Layout12":
            main_book(selection[volume])
        elif volume == "CAD":
            plate.drawings(selection["Layout12"])
        else:
            plate.book(volume, selection[volume])


if __name__ == "__main__":
    main()
