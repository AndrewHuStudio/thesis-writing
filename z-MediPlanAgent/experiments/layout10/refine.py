"""Post-issue local correction. Original frozen choices and model deliveries are immutable."""

from copy import deepcopy
from itertools import product
from zipfile import ZIP_DEFLATED, ZipFile

from tools.layout10.doors import conflicts, opening
from tools.layout10.review import audit
from tools.layout10.search import score
from tools.layout10.walls import solids
from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT
from .audit_site import check
from .bench import get, write
from .cad import write_dxf
from .clearance import clear
from .issue import csv, designs
from .resurvey import barriers, scan

DEST = OUT / "refined2"


def local_ok(p, door):
    # Include both landing rectangles, the leaf at the end of the passage, and the other doors.
    a, b = door["spaces"]
    rooms = [r for r in p["rooms"] if r["id"] in (a, b)]
    walls = [w for w in p["walls"] if set(w["spaces"]).intersection((a, b))]
    fixtures = [f for f in p["furniture"] if f["room_id"] in (a, b)]
    doors = [d for d in p["doors"] if set(d["spaces"]).intersection((a, b))]
    local = {"rooms": rooms, "furniture": fixtures, "doors": doors}
    if any(door["id"] in issue or issue[0] == a for issue in clear(local, 0.9)):
        return False
    return not conflicts(doors, solids(walls, doors), fixtures)


def try_slide(changed, i, walls):
    door = changed["doors"][i]
    w = walls[door["wall_id"]]
    for n, sign in product(range(1, 31), (1, -1)):
        offset = round(door["offset"] + 0.05 * sign * n, 6)
        try:
            proposal = opening(
                w,
                door["spaces"],
                door["kind"],
                offset,
                door["width"],
                door["role"],
                door["id"],
                door["reverse"],
            )
        except ValueError:
            continue
        changed["doors"][i] = proposal
        if local_ok(changed, proposal):
            return True
    changed["doors"][i] = door
    return False


def adjust(plan):
    changed = deepcopy(plan)
    walls = {w["id"]: w for w in plan["walls"]}
    for problem in clear(plan, 0.9):
        if problem[1] != "throat" or problem[2] != "corridor":
            continue
        i = next(i for i, d in enumerate(plan["doors"]) if d["id"] == problem[-1])
        door = plan["doors"][i]
        if not door["id"].startswith("D-") or door["spaces"][0] in plan.get("changes", {}):
            continue
        if try_slide(changed, i, walls):
            continue
        # A fixed counter can prevent relocation. Keep the access point and exterior host.
        for j, d in enumerate(plan["doors"]):
            if (
                d["id"] in ("E-staff", "E-logistics")
                and d["spaces"][0] == problem[0]
                and try_slide(changed, j, walls)
            ):
                break
    changed["solid"] = solids(plan["walls"], changed["doors"])
    return changed


def revise(code, file, old):
    p = adjust(old)
    case = get(file.parent / "input.json")
    if file.name == "issued.json":
        record = get(file.parent / "artifacts.json")
        case["schedule"] = record["program"][1]["schedule"]
        required = record["organization"][1]["required"]
    else:
        required = case["required"]
    assert p["rooms"] == old["rooms"] and p["walls"] == old["walls"] and p["furniture"] == old["furniture"]
    edited = []
    for a, b in zip(old["doors"], p["doors"], strict=True):
        if a == b:
            continue
        assert all(
            a[k] == b[k]
            for k in ("id", "kind", "spaces", "width", "clear_width", "role", "wall_id", "reverse")
        )
        edited.append({"id": a["id"], "from": a["offset"], "to": b["offset"]})
    m, issues, paths = audit(case["project"], p, required)
    collisions = conflicts(p["doors"], p["solid"], p["furniture"])
    p["metrics"].update(m, collisions=len(collisions))
    p["metrics"].update(score=score(p["metrics"], p["params"]["strategy"]))
    p["parent"] = old["digest"]
    p["revision"] = old["revision"] + 1
    p["refinement"] = {"module": "approach-2", "offsets": edited}
    p["issues"] = issues + collisions
    p.pop("digest")
    p["digest"] = fingerprint(p)
    repro = check(case, p)
    contacts = scan(barriers(p), paths)
    checks = {str(w): clear(p, w) for w in (0.6, 0.9, 1.1)}
    ok = bool(
        edited
        and not issues
        and not collisions
        and repro["ok"]
        and not contacts
        and not checks["0.9"]
        and not checks["0.6"]
    )
    dest = DEST / code
    dest.mkdir(exist_ok=True)
    write(dest / "review.json", {"client": repro, "contacts": contacts, "post": checks, "ok": ok})
    write(dest / "plan.json", p)
    write(dest / "paths.json", paths)
    entry = {
        "sheet": code,
        "parent": old["digest"],
        "digest": p["digest"],
        "ok": ok,
        "moved": len(edited),
        "unresolved": len(checks["0.9"]),
        "patient_before": old["metrics"]["patient_m"],
        "patient_after": m["patient_m"],
        "staff_after": m["staff_m"],
        "new_issues": " ".join(p["issues"]),
    }
    if ok:
        entry.update(write_dxf(p, dest / (code + ".dxf"), case["project"]))
    print(code, len(edited), ok, checks["0.9"][:1], issues[:1], flush=True)
    return entry


def main():
    DEST.mkdir(exist_ok=True)
    changes = []
    for code, file in designs():
        plan = get(file)
        if clear(plan, 0.9):
            changes.append(revise(code, file, plan))
    csv(DOC / "refined.csv", changes)
    with ZipFile(DEST / "refined.zip", "w", ZIP_DEFLATED) as z:
        z.write(DOC / "refined.csv", "refined.csv")
        for row in changes:
            base = DEST / row["sheet"]
            for file in sorted(base.iterdir()):
                if file.suffix == ".json" or (file.suffix == ".dxf" and row["ok"]):
                    z.write(file, file.relative_to(DEST).as_posix())
    print(len(changes), sum(row["ok"] for row in changes), sum(row["moved"] for row in changes))


if __name__ == "__main__":
    main()
