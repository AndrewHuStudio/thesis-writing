"""Measure issued cases. Keep a separately requested, post-hoc X08 selection out of the ledger."""

import csv
from statistics import median
from shapely import union_all, Polygon
from experiments.layout07bf.run import write, get
from experiments.layout07bf.holdout import construct
from tools.layout_geometry.audit import fingerprint
from tools.layout09.integrity import slots, envelope
from .bench import STRATA, files
from .plates import read, outline
from . import OUT, DOC


def inspect(mode, k, v, stats):
    path = OUT / mode / k / v
    b = read(k, v)
    o = get(path / "options.json")
    if not b:
        return dict(eligible=0)
    m = outline(b)
    net = sum(r["unit_net_m2"]["value"] * r["count"]["value"] for r in b[0]["brief"]["rooms"])
    info = {k: s for k, s in stats.items() if not isinstance(s, (list, dict))}
    assert all(stats[t] == val for t, val in b[-1].items())
    closed = Polygon(m.exterior)
    broad = union_all(slots(m, float("inf")))
    measured = envelope(m)
    assert all(
        abs(measured[t] - stats[t]) < 0.00001
        for t in ("slit1", "slit4", "slit8", "open", "inside", "hull_fill", "compact", "excess")
    )
    assert (broad & closed).area < 0.00001
    assert broad.area <= stats["open"] + 0.00001
    assert stats["clear6"] <= stats["external_clinics"]
    assert stats["rooms"] + len(stats["seats"]) == stats["program"]
    note = o["alternatives"][stats["candidate"] - 1]["design"]
    info.update(
        halls=len(stats["seats"]),
        chairs=sum(stats["seats"]),
        net=round(net, 3),
        traffic_m2=round(m.area - net, 3),
        all_gaps=round(broad.area, 5),
        wide_only=round(broad.area - stats["slit8"], 5),
        other_recess=round(stats["open"] - broad.area, 5),
        max_length=measured["deepest"],
        small_steps=measured["steps"],
        access6=round(stats["clear6"] / stats["clinics"], 5),
        staff_wait=stats["staff"]["via_wait"],
        staff_count=stats["staff"]["count"],
        staff_m=stats["staff"]["median_m"],
        staff_doors=stats["staff"]["shared_patient_doors"],
        delivery_m=stats.get("logistics", {}).get("median_m"),
        clinic_seam=round(
            sum(length for key, length in stats["seams"].items() if "support" not in key), 3
        ),
        seam_pairs=len(stats["seams"]),
        long_rx=stats["extended"]["longest_m"] if stats["extended"] else None,
        member_recut=sum("request" in x for x in note["cells"].values()) if v == "09" else None,
        cycle=note.get("cycle") if v == "09" else None,
        staff_form=note["back"]["section"] if v == "09" else None,
    )
    if v == "09" and "feedback" in o["journal"]:
        fb = o["journal"]["feedback"]
        info.update(
            trigger=fb["hall"],
            trigger_m=fb["from_m"],
            revised_m=stats["internal_max"][fb["hall"]],
            revised=sum(a["design"].get("cycle") == 1 for a in o["alternatives"]),
        )
    return info


FIELDS = "open inside unassigned hull_fill compact excess slit1 slit4 slit8 max_length small_steps all_gaps wide_only other_recess shared interface_ratio clinic_seam clinical_coverage graph_cycles row4 row6 clear6 access6 traffic_share traffic_m2 occupied chairs direct_hall median_m longest_m detour staff_m staff_wait delivery_m".split()


def summarize(data):
    summary = {}
    rows = [q for q in data.values() if min(z["eligible"] for z in q.values()) > 0]
    for field in FIELDS:
        values = [
            [q[v][field] for q in rows if all(t[field] is not None for t in q.values())]
            for v in ("08", "09")
        ]
        a, b = values
        delta = [round(y - x, 6) for x, y in zip(a, b)]
        summary[field] = dict(
            n=len(a),
            medians=[round(median(t), 5) for t in values],
            totals=[round(sum(t), 5) for t in values],
            median_change=round(median(delta), 5),
            lower=sum(d < 0 for d in delta),
            higher=sum(d > 0 for d in delta),
        )
    return summary


def main():
    DOC.mkdir(exist_ok=True, parents=True)
    ledger = []
    for mode in ("known", "fresh"):
        pair = get(OUT / mode / "paired.json")
        lock = get(OUT / mode / "lock.json")
        seed = get(OUT / mode / "seed.json")
        inputs = get(OUT / mode / "inputs.json")
        assert files() == lock["files"] and fingerprint(files()) == lock["source"]
        assert fingerprint(inputs) == seed["inputs"]
        if mode == "fresh":
            assert seed["time"] > lock["time"]
            assert inputs == {
                f"Y{i:02}": construct(seed["value"] + str(i), s) for i, s in enumerate(STRATA, 1)
            }
        rows = {}
        for k, p in pair.items():
            assert set(p) == {"08", "09"}
            rows[k] = {}
            for v in ("08", "09"):
                c = get(OUT / mode / k / v / "input.json")
                assert c["project"]["joint_program"]["generator"] == "layout" + v
                c["project"]["joint_program"].pop("generator")
                x = get(OUT / mode / "inputs.json")[k]
                x["project"]["joint_program"].pop("generator", None)
                assert c == x
                r = inspect(mode, k, v, p[v])
                rows[k][v] = r
                ledger.append(dict(series=mode, case=k, engine="Layout" + v, **r))
            if min(q["eligible"] for q in rows[k].values()) > 0:
                assert rows[k]["08"]["net"] == rows[k]["09"]["net"]
        write(OUT / mode / "findings.json", dict(details=rows, summary=summarize(rows)))
        print(mode, len(rows))
    with (DOC / "pairs.csv").open("w", encoding="utf-8-sig", newline="") as out:
        table = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for r in ledger for k in r)))
        table.writeheader()
        table.writerows(ledger)


def alternate():
    """Post-hoc sensitivity for the known wide recess. Never replace the registered first choice."""
    from core.store import Store
    from shapely import box
    from tools.layout_design import polygon
    from experiments.layout07bf.run import design, issue
    from experiments.layout07bf.audit import inspect_trial, recheck
    from .check import audit, route_info

    path = OUT / "sensitivity/X08/09"
    path.mkdir(exist_ok=False, parents=True)
    original = OUT / "known/X08/09"
    c = get(original / "input.json")
    store = Store(path / "project.sqlite3")
    log = []
    options = design(store, path, c, 1, log)
    assert options["comparison"] == get(original / "options.json")["comparison"]
    frontier = []
    for a in options["alternatives"]:
        m = a["metrics"]
        mass = union_all(
            [box(*r) for r in a["boxes"].values()] + [polygon(r) for r in a["unions"].values()]
        )
        frontier.append(
            dict(
                candidate=m["candidate"],
                area=union_all(slots(mass, float("inf"))).area,
                exposed=m["external_clinics"],
                longest=m["longest_m"],
            )
        )
    selected = min(frontier, key=lambda v: v["area"])
    choice = next(q for q in options["comparison"] if q["candidate"] == selected["candidate"])
    r = issue(store, path, c, 1, 1, choice, log)
    measured = inspect_trial(c, r)
    a, s, paths = recheck(c, r)
    independent = audit(c, r)
    write(path / "drawing.json", dict(assessment=a, service=s, paths=paths))
    write(
        path / "audit.json",
        dict(independent=independent, verified=measured, routes=route_info(r, s, paths)),
    )
    write(
        path / "selection.json",
        dict(
            options=frontier,
            selected=selected,
            rule="After seeing wide bays on X08, minimize all opposed bays among the same alternatives. Exploratory only.",
        ),
    )
    print(selected, independent["clear6"], independent["row4"], independent["open"])


if __name__ == "__main__":
    main()
