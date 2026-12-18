"""Attempt a one-room extension. Old evidence supplies coordinates only, never valid measurements."""

from copy import deepcopy
from shapely import box, union_all
from core.tools import ToolError
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint
from .network import review
from .assembly import oriented_site


def extension_shapes(rooms, host, area, domain):
    """Test vacant strips along a branch and optional one-bay extensions, in both directions."""
    a, b, c, d = rooms[host].bounds
    vertical = (d - b) >= (c - a)

    def rect(u, v, s, t):
        return box(u, v, s, t) if vertical else box(v, u, t, s)

    if not vertical:
        a, b, c, d = b, a, d, c
    others = union_all([v for k, v in rooms.items() if k != host])
    proposals = []
    for depth in (5, 4.8, 4.5, 5.2):
        w = round(area / depth, 3)
        if w < 3.35 or abs(w * depth - area) > 0.005:
            continue
        for x, x1 in ((a - depth, a), (c, c + depth)):
            # Try ends of existing walls, not only the corridor tip.
            ticks = {b, d}
            for r in rooms.values():
                i, j, s, t = r.bounds
                if not vertical:
                    i, j, s, t = j, i, t, s
                if abs(s - a) < 1e-6 or abs(i - c) < 1e-6:
                    ticks.update((j, t))
            for y in sorted(
                {round(v, 3) for t in ticks if b - 0.001 <= t <= d + 0.001 for v in (t, t - w)}
            ):
                stop = round(y + w, 3)
                branch = rect(a, min(b, y), c, max(d, stop))
                new = rect(round(x, 3), y, round(x1, 3), stop)
                if not domain.covers(branch) or not domain.covers(new):
                    continue
                if (others & branch).area > 1e-6 or (others & new).area > 1e-6:
                    continue
                proposals.append((branch.area - rooms[host].area, abs(depth / w - 1.4073), new, branch))
    return sorted(proposals, key=lambda t: t[:2])


def try_local(result, read, project, brief, pins):
    """Only carry a previously adopted matching patch across a one-row quantity change."""
    from . import KEY, same_organization, value

    history = read([KEY, "spatial_topology", "floor_layout"])
    prior = history[KEY][1]
    tr, top = history["spatial_topology"]
    fr, floor = history["floor_layout"]
    if not prior or not top or not floor or top["brief_revision"] >= pins["brief_revision"]:
        return
    journal = result["journal"]
    log = journal["local"] = dict(parent_revision=fr, attempts=[], status="incompatible")
    if (
        floor["topology_revision"] != tr
        or prior["brief_revision"] != top["brief_revision"]
        or top["open_questions"]
        or top["constraints"]
        or prior["journal"].get("catchments") != journal["catchments"]
    ):
        return
    slots = {r["id"]: r["node_id"] if not r["room_id"] else r["id"] for r in top["instances"]}
    rooms = {slots[r["id"]]: polygon(r) for r in floor["spaces"]}
    parent = next(
        (
            r
            for r in prior["alternatives"]
            if "exteriors" in r
            and same_organization(top, r["patch"])
            and {k: list(v.bounds) for k, v in rooms.items()} == r["boxes"]
        ),
        None,
    )
    if not parent:
        return
    rows = {r["id"]: r for r in brief["rooms"]}
    nodes = {r["id"]: r for r in parent["patch"]["nodes"] if r["room_id"]}
    if set(nodes) != set(rows) or any(
        nodes[k]["name"] != r["name"]
        or nodes[k]["semantics"]["type"] != project["joint_program"]["room_types"][k]
        for k, r in rows.items()
    ):
        return
    changed = [k for k, r in rows.items() if r["count"]["value"] != nodes[k]["quantity"]]
    if len(changed) != 1:
        return
    key = changed[0]
    count = rows[key]["count"]["value"]
    if (
        count != nodes[key]["quantity"] + 1
        or nodes[key]["semantics"]["type"] != "consultation"
        or top["instance_sequences"]["brief:" + key] != count - 1
    ):
        return
    neighbors = [
        b if a == key else a
        for e in top["relations"]
        for a, b in [(e["from_id"], e["to_id"])]
        if key in (a, b)
    ]
    if len(neighbors) != 1 or neighbors[0] not in rooms or not neighbors[0].startswith("pod"):
        return
    host = neighbors[0]
    domain = oriented_site(project["layout_site"] | {"fixed": project.get("fixed_objects", [])})
    proposals = extension_shapes(rooms, host, rows[key]["unit_net_m2"]["value"], domain)
    log.update(status="no_verified_extension", slot=host, available=len(proposals))
    added = f"brief:{key}:{count}"
    for delta, _, new, branch in proposals[:5]:
        rec = deepcopy(parent)
        node = next(n for n in rec["patch"]["nodes"] if n["id"] == key)
        node["quantity"] = count
        rec["boxes"].update({added: list(new.bounds), host: list(branch.bounds)})
        rec["local"] = dict(
            topology_sha256=fingerprint(top),
            floor_sha256=fingerprint(floor),
            added=added,
            host=host,
            extra_corridor_m2=round(delta, 4),
        )
        try:
            issues = review(rec, project, brief, pins)
        except ToolError as e:
            issues = [e.code, str(e)]
        log["attempts"].append(dict(rect=list(new.bounds), issues=issues))
        if issues:
            continue
        m = rec["metrics"]
        m.update(
            candidate=len(result["alternatives"]) + 1,
            local=rec["local"],
            cost=value(m),
            **{k: parent["metrics"][k] for k in ("front", "policy", "mode")},
        )
        result["alternatives"].append(rec)
        result["comparison"].append(m)
        result["comparison"].sort(key=lambda m: m["cost"])
        log.update(status="eligible", candidate=m["candidate"])
        break


def guarded_revision(chosen, old, read):
    if "local" not in chosen:
        return False
    floor = read(["floor_layout"])["floor_layout"][1]
    local = chosen["local"]
    if local["topology_sha256"] != fingerprint(old) or local["floor_sha256"] != fingerprint(floor):
        return False
    from . import same_organization

    patch = deepcopy(chosen["patch"])
    key = local["added"].split(":")[1]
    for node in patch["nodes"]:
        if node["id"] == key:
            node["quantity"] -= 1
    return same_organization(old, patch)
