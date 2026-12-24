"""Re-open the selected Store and recompute measurements, including all frozen trips."""

import json
import sys
from collections import Counter
from shapely import LineString, Point, box, union_all
from core.store import Store
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY
from tools.group_design import handoff
from layout_engine.site import redline, domain, approach_face
from layout_engine.journeys import journeys
from layout_engine.boundaries import enclosure, column_audit
from layout_engine.validation import fingerprint
from .run import DATA, frozen


def check(batch, s):
    folder = DATA / batch
    store = Store(folder / (s + ".sqlite3"))
    result = json.loads((folder / (s + ".result")).read_bytes())
    resumed = folder / (s + ".resume.result")
    if resumed.is_file():
        after = json.loads(resumed.read_bytes())
        if (
            result["status"] != "limit_reached"
            or after["task_id"] != result["task_id"]
            or after["model"] != result["model"]
        ):
            raise ValueError("unrelated continuation")
        result = after
    if result["status"] != "completed":
        raise ValueError("Only completed deliveries may be measured")
    if not __debug__:
        raise RuntimeError("Run with assertions enabled for independent evidence checks")
    p = frozen(s)
    state = store.read([PROJECT, BRIEF, ORG, STUDY])
    assert p == state[PROJECT][1] == state[BRIEF][1]["problem"]
    case = handoff(store)
    f, r = case["floor"], case["check"]
    o = f["intent"]
    plan = f["plan"]
    assert o == state[ORG][1]["intent"]
    d = f["delivery"]
    revision = d["study_revision"]
    chosen = store.read_revision(STUDY, revision)[0]["trials"][d["candidate"] - 1]
    assert not r["errors"]
    walks, errors = journeys(p, o, plan)
    assert not errors and len(walks) == len(p["trips"]) == r["reachable"]
    assert set(p["rooms"]) == set(plan["access"])
    rooms = {k: box(*rect) for k, rect in plan["boxes"].items()}
    walls = union_all(list(rooms.values())).buffer(0.16, join_style="mitre")
    assert domain(p).covers(walls)
    entries = {e["anchor"]: e for e in plan["doors"] if e["kind"] == "entry"}
    target = {}
    for g in p["layout_site"]["entrance_anchors"]:
        key = g["id"]
        e = entries[key]
        assert e["path"][0] == g["point"] and e["path"][-1] == e["point"]
        assert redline(p).buffer(1e-7).covers(LineString(e["path"]))
        assert Point(e["point"]).distance(rooms[e["a"]].boundary) < 1e-6
        entry = plan["entries"][key]
        face = approach_face(p, key)
        target[key] = dict(
            space=plan["names"][e["a"]],
            matched=entry["space"] == entry["target"],
            road_face=e["axis"] == face % 2 and plan["boxes"][e["a"]][face] == e["point"][face % 2],
        )
    posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in plan["columns"]])
    for task, walk in zip(p["trips"], walks, strict=True):
        assert all(task[k] == walk[k] for k in task)
        line = LineString(walk["points"])
        assert walk["points"][0] == walk["points"][-1] == entries[task["gate"]]["point"]
        assert walls.covers(line) and posts.disjoint(line)
        assert abs(line.length - walk["indoor"]) < 0.001
    diag = enclosure(plan)
    assert not diag["axis_holes"] and not diag["wall_cavities_m2"]
    events = [
        json.loads(line)
        for suffix in ([".events", ".resume.events"] if resumed.is_file() else [".events"])
        for line in (folder / (s + suffix)).read_text("utf8").splitlines()
        if line.startswith("{")
    ]
    calls = Counter(e["agent"] for e in events if e["kind"] == "model_request")
    assert set(calls) == {"lead", "analyst", "topology", "layout"}
    supplied_net = sum(r["clear"][k] for k in p["rooms"])
    info = dict(
        batch=batch,
        model=result["model"],
        model_requests=calls,
        selected=d,
        control=chosen["control"],
        project_digest=fingerprint(p),
        redline=redline(p).area,
        buildable=domain(p).area,
        footprint=walls.area,
        use_ratio=walls.area / domain(p).area,
        coverage=walls.area / redline(p).area,
        axes=diag["axis_holes"],
        recess=diag["unassigned_m2"],
        columns=column_audit(plan),
        rooms=len(p["rooms"]),
        paths=len(walks),
        room_net=round(supplied_net, 2),
        hall=r["clear"]["$hall"],
        arrivals=target,
        mean=round(sum(w["indoor"] for w in walks) / len(walks), 2),
        longest=max(walks, key=lambda t: t["indoor"])["id"],
        adjusted=o.get("adjusted", {}),
    )
    return dict(project=p, plan=plan, intent=o, clear=r["clear"], walks=walks, info=info)


def control(batch, s):
    """Replay a selected plan with ONLY the current geometry code, retaining the archived baseline."""
    from layout_engine.validation import measure
    from layout_engine.wings import detail

    p = frozen(s)
    folder = DATA / batch
    store = Store(folder / (s + ".sqlite3"))
    if store.read([BRIEF])[BRIEF][1]["problem"] != p:
        raise ValueError("control needs identical inputs")
    f = handoff(store)["floor"]
    d = f["delivery"]
    study = store.read_revision(STUDY, d["study_revision"])[0]
    c = study["trials"][d["candidate"] - 1]["control"]
    o = f["intent"]
    rows = []
    for plan in (f["plan"], detail(p, o, c)):
        r = measure(p, o, plan)
        if r["errors"] or len(r["lengths"]) != len(p["trips"]):
            raise ValueError("invalid control")
        info = dict(
            gates={k: v["space"] == v["target"] for k, v in plan["entries"].items()},
            gross=r["footprint"],
            interior_posts=sum(
                box(*b).buffer(-0.18).covers(Point(x, y))
                for k, b in plan["boxes"].items()
                if plan["kinds"][k] == "corridor"
                for x, y in plan["columns"]
            ),
            mean=sum(r["lengths"].values()) / len(r["lengths"]),
            errors=r["errors"],
        )
        rows.append(dict(plan=plan, info=info, check=r))
    return dict(project=fingerprint(p), intent=o, control=c, stages=rows)


if __name__ == "__main__":
    for item in sys.argv[1:]:
        s, batch = item.split("=")
        s, operation = s.split(".") if "." in s else (s, "checked")
        data = {"control": control, "checked": check}[operation](batch, s)
        path = DATA / batch / (s + "." + operation + ".json")
        if path.exists() and json.loads(path.read_bytes()) != json.loads(json.dumps(data)):
            raise ValueError("stored audit differs")
        path.write_text(json.dumps(data, ensure_ascii=False), "utf8")
        print(s, data.get("info", operation), flush=True)
