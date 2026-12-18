"""Reopen the published data without SQLite, verify the receipts and audit plans across all sites."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from shapely import Polygon, union_all
from .holdout import confirm
from tools.layout_design import Snapshot, polygon
from tools.layout_quality import measure
from tools.layout_units import service_project
from tools.layout_journeys import service
from tools.layout07.network import flow_review
from tools.layout_geometry.audit import fingerprint
from tools.layout07.proposal import quality
from tools.layout_embedding import formal_graph
from .run import get, write, ROOT


def recheck(case, r):
    f, t, m = r["floor"], r["topology"], r["metrics"]
    b, p = case["brief"], case["project"]
    state = {
        "project": (b["project_revision"], p),
        "design_brief": (t["brief_revision"], b),
        "spatial_topology": (f["topology_revision"], t),
    }
    a = measure(Snapshot(lambda keys: {k: state[k] for k in keys}), f)
    q = service_project(p, b)
    s = service(f, a, q)
    assert fingerprint(a) == r["proof"]["assessment_sha256"]
    assert fingerprint(s) == r["proof"]["service_sha256"]
    paths = []
    if "flow_sha256" in r:
        stats, paths = flow_review(f, a, s, q)
        assert fingerprint(paths) == r["flow_sha256"]
        assert all(m[k] == v for k, v in stats.items())
    return a, s, paths


def inspect_trial(case, r):
    a, s, paths = recheck(case, r)
    f, t, m = r["floor"], r["topology"], r["metrics"]
    b, p = case["brief"], case["project"]
    q = service_project(p, b)
    recomputed = quality(f, a, s, formal_graph(t), q)
    assert all(m[k] == v for k, v in recomputed.items())
    assert a["summary"]["eligible"] and not m["equipment_failed"]
    assert m["fit"] == m["clinics"] == s["complete"] == s["requested"]
    assert not m["extended"] or m["extended"]["complete"] == m["clinics"]
    doors = a["audit"]["openings"]
    assert all(z["status"] == "valid" for z in doors)
    assert len(a.get("interfaces", [])) == len(p.get("layout_interfaces", []))
    assert all(z["status"] == "passed" for z in a.get("interfaces", []))
    required = {z["id"]: z["count"]["value"] for z in b["rooms"]}
    sizes = {z["id"]: z["unit_net_m2"]["value"] for z in b["rooms"]}
    rows = [z for z in f["spaces"] if z.get("room_id")]
    assert Counter(z["room_id"] for z in rows) == required
    error = max(abs(polygon(z).area - sizes[z["room_id"]]) for z in rows)
    assert error <= 0.00500001
    spaces = [polygon(z) for z in f["spaces"]]
    mass = union_all(spaces)
    assert sum(z.area for z in spaces) - mass.area < 0.00001
    site = p["layout_site"]
    allowed = union_all([polygon(z) for z in site["buildable_areas"]])
    for z in p.get("fixed_objects", []):
        allowed = allowed - polygon(z)
    assert (mass - allowed).area < 0.00001
    assert len(mass.interiors) == m["courts"] and not m["unusable_holes"]
    interfaces = a["audit"]["flow_interactions"]
    shared = next(
        (u["shared_path_m"] for u in interfaces if set(u["kinds"]) == {"clean_supply", "soiled_material"}),
        None,
    )
    return dict(
        m,
        rooms=len(rows),
        openings=len(doors),
        windows=len(a.get("interfaces", [])),
        area_error=round(error, 8),
        soiled_clean_m=shared,
        shortest_door=round(min(o["width_m"] for o in doors), 4),
        geometry=r["proof"]["geometry_sha256"],
        assessment=fingerprint(a),
        service=fingerprint(s),
        flow=fingerprint(paths),
        revision=r["revision"],
    )


def verify(folder):
    c = get(folder / "input.json")
    o = get(folder / "options.json")
    assert o["source_sha256"] == fingerprint([c["project"], c["brief"]])
    stats = []
    if (folder / "result.json").exists():
        issues = get(folder / "result.json")["issues"]
        expected = o["comparison"][:1] if folder.name == "rebuilt" else o["comparison"]
        assert len(expected) == len(issues)
        assert [z["candidate"] for z in issues] == [z["candidate"] for z in expected]
    for file in sorted(folder.glob("r[0-9][0-9].json")):
        r = get(file)
        assert r["metrics"] in o["comparison"]
        stats.append(inspect_trial(c, r))
    if (folder / "result.json").exists():
        assert [z["geometry"] for z in issues] == [z["geometry"] for z in stats]
    print(folder.parent.name, folder.name, len(stats), flush=True)
    return folder.relative_to(ROOT).as_posix(), stats


if __name__ == "__main__":
    tasks = confirm(ROOT / "blind")
    for name, c in tasks.items():
        assert get(ROOT / "blind" / name / "input.json") == c
    folders = [
        p.parent
        for group in ("final", "blind", "revision-final-T", "revision-final-S")
        for p in sorted((ROOT / group).glob("*/input.json"))
    ]
    assert len(folders) == 26
    with ProcessPoolExecutor(max_workers=5) as pool:
        result = dict(pool.map(verify, folders))
    write(ROOT / "audit.json", result)
    print("Verified", sum(map(len, result.values())))
