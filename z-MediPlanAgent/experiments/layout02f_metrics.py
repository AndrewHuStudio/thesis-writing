"""Reconcile exclusive land classes, service populations, paths and gate outcomes."""
from collections import defaultdict, Counter
from csv import DictWriter
from math import ceil
from statistics import mean
import argparse
from pathlib import Path

from shapely import box, get_parts, Polygon, union_all
from shapely.geometry import mapping

from experiments.layout02f_run import F, read, save, fingerprint
from experiments.layout_scale_metrics import shape

SUPPORT = {"storage","auxiliary_room","waste_handling","staff_support","office","hospital_logistics",
           "building_services","equipment_room","sterile_supply","medication_preparation",
           "patient_preparation","service_work_area","toilet"}
REASONS = dict(room="任务房间及候诊",support="任务列明的辅助用房",corridor="有实例的交通",
               entrance="入口实例",void="轮廓围合但无用途",thin_internal="内部不足2m开运算的残片",
               court="分割前预留的非通行采光庭，精确匹配围合孔",public_open="有明确任务的室外公共场地",
               notch="可建范围内，凸包与外轮廓之间的外部余地",thin_external="凹口中2m闭运算可消除的部分",
               unused="凸包以外未开发的可建土地",setback="场地内、可建范围外")


def ledger(layout,audit,reserved):
    rooms = {r["id"]:shape(r) for r in layout["spaces"]}
    footprint = union_all(list(rooms.values()))
    shell = union_all([Polygon(g.exterior) for g in get_parts(footprint)])
    holes = shell-footprint
    site = shape(layout["site"]["boundary"])
    land = union_all([shape(v) for v in layout["site"]["buildable_areas"]])
    planned = [box(*v) for v in reserved]
    verified = [g for g in get_parts(holes) if g.area and any(g.equals(b) for b in planned)
                and min(g.bounds[2]-g.bounds[0],g.bounds[3]-g.bounds[1])>=6-1e-6]
    garden = union_all(verified) if verified else Polygon()
    void = holes-garden
    core = void.buffer(-1,join_style="mitre").buffer(1,join_style="mitre") & void
    notch = (land & shell.convex_hull)-shell
    thin = shell.buffer(1,join_style="mitre").buffer(-1,join_style="mitre") & notch
    geom = dict(void=core,thin_internal=void-core,court=garden,thin_external=thin,notch=notch-thin,
                unused=land-shell.convex_hull,setback=site-land)
    origins = defaultdict(list)
    by_usage, touched, exposure = Counter(),defaultdict(set),{}
    for flow in audit["circulation"]:
        for k in flow["route"]:
            touched[k].add(flow["kind"])
    def add(name,poly,**kw):
        origins[name].append(dict(area=poly.area,bounds=poly.bounds,geometry=mapping(poly),**kw))
    for r in audit["spaces"]:
        kind,k = r["type"],r["id"]
        label = kind if kind in ("entrance","corridor") else ("support" if kind in SUPPORT else "room")
        uses = sorted(touched[k])
        add(label,rooms[k],key=k,service=uses)
        if kind=="corridor":
            by_usage["+".join(uses) or "unassigned"] += rooms[k].area
        if kind in ("consultation","treatment","examination"):
            exposure[k] = dict(outer=(rooms[k].boundary & shell.boundary).length,
                               court=(rooms[k].boundary & garden.boundary).length)
    for name,poly in geom.items():
        for g in get_parts(poly):
            if g.area>1e-8:
                add(name,g,borders=[k for k,p in rooms.items() if (g.boundary & p.boundary).length>.01])
    areas = {k:sum(v["area"] for v in origins[k]) for k in REASONS}
    residual = site.area-sum(areas.values())
    assert abs(residual)<1e-5 and abs(sum(by_usage.values())-areas["corridor"])<1e-5
    return dict(areas=areas, parts=origins, reasons=REASONS,service_by_combination=by_usage,
                facade=exposure, unmatched_courts=len(planned)-len(verified), site=site.area,
                buildable=land.area,residual=residual, perimeter=shell.length,
                bounding_fill=footprint.area/footprint.envelope.area)


def distribution(nums):
    ordered = sorted(nums)
    if not ordered:
        return {}
    return dict(mean=mean(nums),p90=ordered[ceil(.9*len(nums))-1],max=max(nums))


def measure(folder):
    rec = read(folder/"result.json")
    layout,audit,usage,network = [read(folder/(k+".json")) for k in ("floor_layout","audit","usage","routes")]
    assert rec["geometry_hash"]==fingerprint(layout)==audit["layout"]["sha256"]
    table = ledger(layout,audit,rec["reserved"])
    save(folder/"land.json",table)
    a = table["areas"]
    metrics = rec["metrics"]
    external = [o for o in audit["openings"] if not o["to_id"]]
    placed = sum(o["status"]=="valid" for o in audit["openings"])
    approach = {o["from_id"]:o["approach"]["length_m"] for o in external}
    flow = metrics["flows"]
    lengths = {k:distribution([r["length"] for r in network["routes"] if r["kind"]==k]) for k in flow}
    tested = sum(usage["tested"].values())
    gross = metrics["brief_gross_target_m2"]
    occupied = metrics["occupied_m2"]
    contacts = table["facade"]
    valid = (audit["status"]=="passed" and metrics["approved_access_realized"]==metrics["approved_access_total"]
             and all(t["realized"]==t["total"] for t in flow.values()) and not network["blocked"]
             and placed==len(layout["openings"]) and len(approach)==len(layout["site"]["entrance_anchors"])
             and metrics["assigned_target_pairs_total"]==metrics["assigned_target_pairs_reached"]
             and metrics["room_targets_within_1pct"]==metrics["room_area_targets"]
             and not usage["failures"] and not table["unmatched_courts"]
             and a["void"]+a["thin_internal"]<1e-6 and occupied<=gross)
    row = dict(n=rec["n"],phase=rec["phase"],mode=rec["strategy"],seed=rec.get("seed"),site=rec.get("perturbation"),
               passed=valid,allowance_ok=occupied/.9<=gross,geometry=audit["status"]=="passed",
               access=metrics["approved_access_realized"],required=metrics["approved_access_total"],
               doors=placed,entrances=len(approach),opening_total=len(layout["openings"]),
               realized=sum(r["realized"] for r in flow.values()),paths=len(audit["circulation"]),
               blocked=len(network["blocked"]),used=tested-len(usage["failures"]),tested=tested,
               seats=usage["seats"],unknown=len(usage["unknown"]),moved=len(rec.get("moved",{})),
               occupied=occupied,gross=gross,estimate=occupied/.9,perimeter=table["perimeter"],
               fill=table["bounding_fill"],outer=sum(v["outer"]>.5 for v in contacts.values()),
               courtyard=sum(v["court"]>.5 for v in contacts.values()),clinical=len(contacts),
               perimeter_groups=metrics["continuous_group_count"],groups=metrics["function_groups"],
               generation=rec["generation_s"],audit=rec["audit_s"],usage=rec["use_s"],
               exterior_max=max(approach.values()),unserved=a["corridor"]-sum(
                   v["covered"] for v in network["service"].values()),
               sha256=rec["geometry_hash"],**a)
    for kind,stats in flow.items():
        row[kind] = stats["mean_m"]
        row[kind+"_90"] = stats["p90_m"]
        row[kind+"_outside"] = lengths[kind].get("mean")
    row["clean_dirty"] = sum(v for k,v in table["service_by_combination"].items()
                             if "clean_supply" in k and "soiled_material" in k)
    return row


def collect(root):
    data = []
    for file in sorted(root.glob("*/*/*/*/result.json")):
        rec = read(file)
        if rec["phase"] in ("pilot","repeat","main","control","site"):
            if rec.get("audit")=="passed":
                data.append(measure(file.parent))
            else:
                data.append(dict(n=rec["n"],phase=rec["phase"],mode=rec["strategy"],seed=rec.get("seed"),
                                 geometry=False,passed=False,site=rec.get("perturbation"),reason=rec.get("audit",rec["status"])))
    save(root/"metrics.json",data)
    with (root/"trials.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = DictWriter(f,fieldnames=list(dict.fromkeys(k for row in data for k in row)))
        writer.writeheader()
        writer.writerows(data)
    print(Counter((r["phase"],r["n"],r["passed"]) for r in data))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path,nargs="?",default=F)
    collect(parser.parse_args().root)
