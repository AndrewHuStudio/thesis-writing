"""Independent, auditable counts, room distribution, functional fronts and actual circulation."""

from collections import Counter, defaultdict
from itertools import combinations, product

import shapely as sh

from tools.layout12.review_routes import TRANSIT
from tools.layout14.schedule import brief_issues
from tools.layout15.measure import assess, schedule

from .journeys import journeys
from .topology import organize


def frozen(approved, c, org):
    errors = []
    for key in (
        "vertical",
        "hospital",
        "acute",
        "inpatient",
        "allocation",
        "inferred",
        "load",
        "positioning",
        "compact",
    ):
        if approved[key] != c[key]:
            errors.append("changed:" + key)
    if org != organize(approved, org["form"]):
        errors.append("changed:organization")
    site = c["project"]["layout_site"]
    actual = site["entrance_anchors"]
    if len(actual) != len(org["entrances"]):
        errors.append("changed:door_count")
    for a, b in zip(org["entrances"], actual):
        if (b if "first" in a else {k: v for k, v in b.items() if k != "first"}) != a:
            errors.append("changed:entrance/" + a["id"])
    unchanged = site | {"entrance_anchors": approved["project"]["layout_site"]["entrance_anchors"]}
    restored = c | {"project": c["project"] | {"layout_site": unchanged}}
    return errors + brief_issues(approved, restored)


def prototype(plan, data):
    # Names do not enter the signature. Measure how much of the unit mix repeats another group.
    groups = defaultdict(list)
    shares = Counter()
    rooms = data["rooms"]
    for r in plan["rooms"]:
        key = r["id"]
        group = r["group"]
        cat = group
        if r["kind"] == "corridor":
            cat = "后勤交通" if r.get("zone") == "back" else "公共交通"
        elif r["kind"] in ("lobby", "vestibule"):
            cat = "门厅集散"
        elif group in data["units"]:
            cat = "门诊单元"
        shares[cat] += rooms[key]["sqm"]
        if r["kind"] not in TRANSIT:
            groups[group].append(r)

    def signature(rows):
        return Counter((r["kind"], *(round(s / 1.5) for s in sorted(rooms[r["id"]]["m"]))) for r in rows)

    active = {k: signature(rs) for k, rs in groups.items() if len(rs) >= 3}
    scores = []
    for a, b in combinations(active, 2):
        score = 2 * sum((active[a] & active[b]).values()) / (active[a].total() + active[b].total())
        scores.append([a, b, round(score, 4)])
    repeated = {key for a, b, s in scores if s >= 0.8 for key in (a, b)}
    area = sum(shares.values())
    return {
        "group_m2": {k: round(v, 2) for k, v in shares.items()},
        "shares": {k: round(v / area, 5) for k, v in shares.items()},
        "area_m2": round(area, 2),
        "profiles": len(active),
        "similarity": scores,
        "lookalike": sorted(repeated),
        "repeat_fraction": round(len(repeated) / max(1, len(active)), 4),
    }


def neighbors(p, org, errors):
    poses = defaultdict(list)
    walls = defaultdict(list)
    doors = defaultdict(list)
    for r in p["rooms"]:
        poses[r.get("use")].append(r)
        if r["kind"] == "consultation":
            poses["consult"].append(r)
    for w in p["walls"]:
        walls[frozenset(w["spaces"])].append(w["length"])
    for d in p["doors"]:
        doors[frozenset(d["spaces"])].append(d["kind"])
    results = []
    for a, b in org["adjacency"]:
        choices = []
        for x, y in product(poses[a], poses[b]):
            if a in ("waiting", "consult") and x["group"] != y["group"]:
                continue
            key = frozenset([x["id"], y["id"]])
            choices.append(
                {
                    "left": x["id"],
                    "right": y["id"],
                    "wall": round(sum(walls[key]), 4),
                    "openings": doors[key],
                    "gap": round(sh.box(*x["box"]).distance(sh.box(*y["box"])), 4),
                    "common_access": x.get("via") == y.get("via"),
                }
            )
        if not choices:
            errors.append("missing_relation:" + a + "/" + b)
        results.append({"pair": [a, b], "pairs": choices})
    return results


def examine(r):
    p, c = r["plan"], r["case"]
    if not r["clearance"].get("ok"):
        raise ValueError("Unverified paths")
    info = schedule(p)
    org = r.get("organization")
    errors = []
    relations = []
    if org:
        layout = Counter(a["group"] for a in p["rooms"] if a["kind"] == "consultation")
        levels = c["vertical"]
        all_items = [(g, n) for groups in levels.values() for g, n in groups.items()]
        if sorted(all_items) != sorted(c["hospital"].items()):
            errors.append("hospital_balance")
        if dict(layout) != levels["1"]:
            errors.append("ground_balance")
        relations = neighbors(p, org, errors)
        if c["lab"] and not any(d["id"] == "X-specimen" for d in p["doors"]):
            errors.append("specimen_transfer")
        if c["pharmacy"] and not any(
            "window" in x["openings"]
            for rel in relations
            if rel["pair"] == ["counter", "dispensing"]
            for x in rel["pairs"]
        ):
            errors.append("drug_transfer")
        if not p.get("windows"):
            errors.append("no_facade_windows")
    links = journeys(p, r["clearance"], c)
    errors.extend(links["issues"])
    routes = links["summary"]
    quality = assess(p) | prototype(p, info)
    quality.update(
        outpatient_m=routes["patient"]["mean_m"],
        staff_wait=routes["staff"]["through_wait"],
        waste_public=routes["waste"]["through_public"],
        service_max_m=links["service_max_m"],
        ground=len(c["departments"]),
        windows=len(p.get("windows", [])),
        columns=len(p["grid"]["columns"]),
    )
    warnings = []
    if quality["staff_wait"]:
        warnings.append("staff_wait")
    if quality["waste_public"]:
        warnings.append("waste_public")
    if org and org["proposed"]:
        warnings.append("shared_site_access")
    if links["contacts"].get("waste-logistics", {}).get("pairs"):
        warnings.append("clean_soiled_contact")
    if quality["repeat_fraction"] > 0.5:
        warnings.append("repeated")
    if quality["straight"]["m"] > 45:
        warnings.append("continuous_street")
    return {
        "ok": not errors,
        "issues": errors,
        "warnings": warnings,
        "metrics": quality,
        "relations": relations,
        "vertical": c.get("vertical", {"1": c["departments"]}),
        "journeys": links,
    }
