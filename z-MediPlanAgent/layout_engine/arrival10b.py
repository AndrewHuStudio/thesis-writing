"""Repartition an explicitly released entry recess and its attached public hall.
No unclassified outdoor area is available for automatic conversion.
"""

from copy import deepcopy
from shapely import box, Point, Polygon
from .form_lines import sweep
from .floor_concept import failures
from .traffic import validate_graph
from .form_refit import shell
from .layer_patch import schedule
from .concept_grid import review_with_grid
from .site import domain
from .validation import measure
from .brief_grid import exterior
from .joint_search import operations


def recess(p, row, *, designation, protected=()):
    if designation != "unprogrammed":
        return None
    z = row["plan"]
    door = next(e for e in z["doors"] if e["b"] == "@main")
    main = door["a"]
    r = z["boxes"][main]
    j = door["axis"]
    t = 1 - j
    f = j if abs(door["point"][j] - r[j]) < 1e-6 else j + 2
    # A caller cannot supersede an explicit outdoor designation on a
    # published frontage by passing a different local class.
    uses = row.get("intent", {}).get("concept", {}).get("exterior_uses", ())
    if any(e["node"] == main and e["side"] == f and e["use"] != "unprogrammed" for e in uses):
        return None
    for v in row["check"]["enclosure"]["other_recesses"]:
        if v["condition"] != "entry":
            continue
        a = v["bounds"]
        area = box(*a)
        if abs(area.area - v["area_m2"]) > 0.001 or area.distance(Point(door["point"])) > 0.001:
            continue
        if not domain(p).covers(area.buffer(0.16, join_style="mitre")):
            continue
        if any(area.intersection(Polygon(y["outline"])).area > 1e-7 for y in z["courts"]):
            continue
        if any(area.intersection(y).area > 1e-7 for y in protected):
            continue
        if any(area.intersection(box(*b)).area > 1e-7 for b in z["boxes"].values()):
            continue
        if abs(a[(f + 2) % 4] - r[f]) > 0.001:
            continue
        ends = [k for k in (t, t + 2) if abs(r[k] - a[k]) < 0.001]
        if len(ends) != 1:
            continue
        edge = (ends[0] + 2) % 4
        # Flanks on both sides must have a real frontage.
        flanks = []
        for y in (t, t + 2):
            candidates = [
                k
                for k, b in z["boxes"].items()
                if k != main
                and abs(b[(y + 2) % 4] - a[y]) < 0.001
                and min(b[j + 2], a[j + 2]) - max(b[j], a[j]) > 0.5
            ]
            if not candidates:
                break
            flanks.append(min(candidates, key=lambda k: abs(z["boxes"][k][f] - a[f])))
        if len(flanks) == 2:
            return dict(
                main=main, face=f, edge=edge, strip=a, flanks=flanks, protected=[p.wkt for p in protected]
            )
    return None


def proposal(row, site):
    z = row["plan"]
    original = row["intent"]
    ix = deepcopy(original)
    c = ix["concept"]
    g = ix["graph"]
    s = ix["sizes"]
    main = site["main"]
    stem = main + "_branch"
    if stem in g["nodes"]:
        raise ValueError(stem)
    boxes = deepcopy(z["boxes"])
    a = site["strip"]
    f = site["face"]
    edge = site["edge"]
    t = edge % 2
    head = boxes[main]
    tail = boxes[stem] = head[:]
    tail[(edge + 2) % 4] = a[edge]
    head[edge] = a[edge]
    head[f] = a[f]

    def side(v):
        return (v - a[edge]) * (1 if edge >= 2 else -1) > 0

    g["nodes"][stem] = dict(g["nodes"][main], name="厅内分配")
    s[stem] = dict(
        area=s[main]["short"] ** 2,
        short=s[main]["short"],
        cap=s[main]["cap"],
        aspect=s[main]["aspect"],
        programme_target=box(*tail).area,
    )
    c["hierarchy"][stem] = c["hierarchy"][main]
    c["clear_span"].append(stem)
    c["catchments"]["main"].append(stem)
    positions = {q["id"]: q for q in z["doors"]}
    changed = []
    for e in g["relations"]:
        if main not in (e["a"], e["b"]) or e["type"] == "interface" or e["id"] not in positions:
            continue
        if side(positions[e["id"]]["point"][t]):
            e["a" if e["a"] == main else "b"] = stem
            changed.append(e["id"])
    if not changed:
        raise ValueError("empty branch")
    g["relations"].append(
        dict(
            a=main,
            b=stem,
            id="hall/" + stem,
            type="open",
            width=round(
                min(
                    next(e["width"] for e in z["doors"] if e["b"] == "@main"), tail[3 - t] - tail[1 - t] - 0.8
                ),
                1,
            ),
            roles=["patient", "staff"],
            level="must",
            source="layout-study",
            basis="连续门厅内部开敞连接",
        )
    )
    c["hall_split"] = site | dict(stem=stem, redirected=changed)
    return ix, dict(boxes=boxes, gates=schedule(z))


def run(p, d, row, site, moves="0101", rigid=True):
    from shapely import from_wkt

    protected = [from_wkt(v) for v in site["protected"]]
    if recess(p, row, designation="unprogrammed", protected=protected) != site:
        raise ValueError("no matching entry reserve")
    ix, pose = proposal(row, site)
    validate_graph(ix["graph"])
    pitch = row["plan"]["pitch"]
    seed = 1
    trace = dict(source=row["check"]["plan_id"], site=site, initial=pose, steps=[])
    old = row["plan"]["boxes"]
    main = site["main"]
    # Include the full band along the entry front. Staff and pharmacy may
    # redistribute their internal circulation along the same structural bay.
    face = site["face"]
    sign = 1 if face < 2 else -1
    datum = pose["boxes"][main][(face + 2) % 4]
    active = {k for k, b in pose["boxes"].items() if sign * (b[face] - datum) < pitch}

    trace["active"] = sorted(active)
    for j, axis in enumerate(moves):
        shape = shell(pose["boxes"])
        ctrl = dict(
            pitch=pitch,
            radius=round(pitch * 10),
            budget=0.82,
            seed=seed,
            transition=j == 0,
            shell_dm2=round((shape.buffer(0.16, join_style="mitre").area - shape.area) * 100),
        )
        ctrl["preserve_rooms"] = rigid
        data = ix | dict(gates=d["gates"])
        step = sweep(
            d["effective"],
            data,
            pose,
            int(axis),
            dict(consult=[1.19, 1.357, 1.512], depth=[3.616, 4.353, 5.252]),
            ctrl,
            active=active,
        )
        trace["steps"].append(step)
        if "position" not in step:
            break
        pose = step["position"]
        # A moving exterior changes the wall take-up. Reuse measured
        # take-up in the same section before spending time on the grid.
        for _ in range(3):
            mass = shell(pose["boxes"])
            built = mass.buffer(0.16, join_style="mitre").area
            step["shell"] = round(built, 4)
            if built <= p["gross"][1] or j == 0:
                break
            ctrl["shell_dm2"] = max(ctrl["shell_dm2"] + 1, round(100 * (built - mass.area)))
            step = sweep(
                d["effective"],
                data,
                pose,
                int(axis),
                dict(consult=[1.19, 1.357, 1.512], depth=[3.616, 4.353, 5.252]),
                ctrl,
                active=active,
            )
            trace["steps"].append(step)
            if "position" not in step:
                break
            pose = step["position"]
        if "position" not in step:
            break
        if shell(pose["boxes"]).buffer(0.16, join_style="mitre").area > p["gross"][1]:
            step["errors"] = ["gross before grid"]
            continue
        res = review_with_grid(d["effective"], ix["graph"], ix["sizes"], pose, pitch, seed)
        step["errors"] = res["errors"][:5]
        if res["errors"]:
            continue
        plan = res["plan"]
        c = measure(p, ix, plan)
        ops = operations(p, d | dict(graph=ix["graph"], concept=ix["concept"]), plan, c)
        site_result = exterior(p, plan, d | dict(graph=ix["graph"], concept=ix["concept"]))

        issues = (
            list(failures(ix["concept"], plan, ix["graph"]))
            + c["errors"]
            + ops["issues"]
            + ops["entry"]["review"]
            + site_result["alerts"]
        )
        if any(
            shell(plan["boxes"]).buffer(0.16, join_style="mitre").intersection(area).area > 1e-7
            for area in protected
        ):
            issues.append("protected exterior")
        space = ix["sizes"][main]
        combined = c["areas"][main] + c["areas"][ix["concept"]["hall_split"]["stem"]]
        if not space["area"] <= combined <= space["cap"]:
            issues.append("combined hall area")
        step["errors"] = issues[:5]
        if issues:
            continue
        trace["changed"] = [k for k in p["rooms"] if old[k] != plan["boxes"][k]]
        trace["resized"] = [
            k
            for k in p["rooms"]
            if any(
                abs(old[k][i + 2] - old[k][i] - plan["boxes"][k][i + 2] + plan["boxes"][k][i]) > 0.001
                for i in (0, 1)
            )
        ]
        return dict(
            trace=trace,
            plan=plan,
            intent=ix,
            check=c,
            errors=[],
            search=dict(operations=ops, site_check=site_result, events=[]),
        )
    return dict(trace=trace, errors=step.get("errors") or [step["status"]])
