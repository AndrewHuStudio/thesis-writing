"""Read receipts, check access and actual openings, render one measured concept."""

from audit import audit, shapes, Point, nx
from pilot import *
from itertools import combinations
from shapely import LineString
from dimensions import net_spaces
from sheet import plot
import pymupdf as fitz


def verify(plan):
    net = net_spaces(plan, design)
    segments = []
    staff = nx.Graph()
    public = nx.Graph()
    for d in plan["doors"]:
        j = 1 - d["axis"]
        pt = d["point"]
        coords = [pt[:], pt[:]]
        coords[0][j] -= d["width"] / 2
        coords[1][j] += d["width"] / 2
        segments.append(LineString(coords))
        a, z, m = d["a"], d["b"], d["mode"]
        if m in ("counter", "pending"):
            continue
        for k in (a, z):
            if k:
                assert (
                    net[k].distance(Point(pt))
                    <= design["wall"] / design["metres_per_unit"] / 2 + 1e-6
                )
        if m != "main":
            staff.add_edge(a, z or "@office")
        if m in ("main", "patient", "public"):
            public.add_edge(a, z or "@main")
    assert all(not x.intersects(y) for x, y in combinations(segments, 2))
    paths = {}
    for k in aim:
        permitted = [
            v
            for v in staff
            if v in members or v == k or v == "@office" or b["rooms"][v]["kind"] == "waiting"
        ]
        paths[k] = nx.shortest_path(staff.subgraph(permitted), "@office", k)
    assert all(
        nx.has_path(public, "@main", k)
        for k, r in b["rooms"].items()
        if r["kind"] == "consultation"
    )
    # Keep controlled rooms terminal; report geometry, never infer permissions.
    return paths


def summarize():
    options = []
    for tag in (sys.argv[2:] or ["base", "testD", "span"]):
        folder = HERE / tag
        for solved in json.loads((folder / "equal.json").read_bytes())["results"]:
            f = folder / solved["file"]
            row = json.loads(f.read_bytes())
            plan = solved["plan"]
            row["plan"] = plan
            if "parts" not in plan:
                continue
            facts = audit(row["base"], plan)
            if not all(facts["continuous"].values()):
                continue
            facts["terminal_paths"] = verify(plan)
            metrics = facts["metrics"]
            if min(min(w) for w in metrics["widths"].values()) < design["clear_goal"]:
                continue
            if json.loads((folder / "input.json").read_bytes())["guided"]:
                rank = (sum(w[2] <= 0 for w in facts["walls"]), metrics["walk_mean"])
                options.append((rank, tag, f.name, row, facts))
    return min(options, key=lambda item: item[0])


if __name__ == "__main__":
    _, tag, name, row, facts = summarize()
    print(tag, name)
    out = HERE / sys.argv[1]
    out.mkdir()
    # An earlier drawing's directional callout is not a room requirement.
    display = json.loads(json.dumps(b))
    for room in display["rooms"].values():
        if room.get("source") == "Analyst":
            room.pop("annotation", None)
    record = dict(
        brief=display,
        base=row["base"],
        plan=row["plan"],
        design=design,
        source=[tag, name],
        **facts
    )
    target = out / "locked.json"
    target.write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
    (out / "lock-digest.json").write_text(
        json.dumps(dict(sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
    )
    path = out / "plan.pdf"
    plot(path, out)
    doc = fitz.open(path)
    assert len(doc) == 1
    page = doc[0]
    text = page.get_text()
    assert text.count("诊室 ") >= 15
    print(path, page.rect)
