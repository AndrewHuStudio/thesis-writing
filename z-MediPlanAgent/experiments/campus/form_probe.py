"""Local form probe using the accepted or measured incumbent, never writing a project."""

from datetime import datetime
import sys
from shapely import box, union_all
from .form_sources import ROOT07, ORIGINAL
from .scale_run import load, write, local_env, offline
from layout_engine.layer_patch import schedule
from layout_engine.form_lines import sweep
from layout_engine.validation import measure, fingerprint
from layout_engine.concept_grid import review_with_grid
from layout_engine.programme_area import policy, allocate


def log(text):
    with (ROOT07 / "progress.md").open("a", encoding="utf8") as f:
        f.write(f"{datetime.now()} {text}\n")


def source(label):
    folder = ORIGINAL / label
    project = load(folder / "input.json")["project"]
    if label == "small":
        data = load(folder / "repair/handoff.json")["floor"]
        seed = 2718
    else:
        data = load(folder / "layout-replay.json")["study"]
        seed = data["trials"][0]["control"]["seed"]
        data = dict(intent=data["intent"], plan=data["trials"][0]["plan"])
    plan = data["plan"]
    i = data["intent"]
    ck = measure(project, i, plan)
    rec = load(ORIGINAL / "matrix.json")[label]
    assert not ck["errors"] and ck["plan_id"] == rec["geometry"] and fingerprint(project) == rec["project"]
    assert (
        i["building"]
        and i["binding"] == rec["source_binding"]
        or label == "medium"
        and i["building"] == load(folder / "repair-failure.json")["intent"]["building"]
    )
    return project, data, seed


def profile():
    return load(ROOT07 / "sources.json")["stats"]["all"]


def geometry(boxes):
    shape = union_all([box(*r) for r in boxes.values()])
    return [list(pt) for pt in shape.simplify(0.001).exterior.coords] if shape.geom_type == "Polygon" else []


def trial(label, axes, rad, budget):
    pr, data, seed = source(label)
    plan = data["plan"]
    i = data["intent"]
    g = i["graph"]
    prof = profile()
    q, s = allocate(pr, g, i["sizes"], i["concept"], policy(pr))
    i = i | dict(area_policy=policy(pr), sizes=s)
    shell = union_all([box(*r) for r in plan["boxes"].values()])
    ctrl = dict(
        radius=rad,
        budget=budget,
        seed=seed,
        pitch=plan["reference_pitch"],
        shell_dm2=round((shell.buffer(0.16, join_style="mitre").area - shell.area) * 100),
    )
    pos = dict(boxes=plan["boxes"], gates=schedule(plan))
    out = dict(control=ctrl, label=label, history=[], before=geometry(pos["boxes"]), verified=False)
    for j in axes:
        line = sweep(q, i, pos, int(j), prof, ctrl)
        out["history"].append(line)
        if "position" not in line:
            break
        pos = line["position"]
    if not any("position" in h for h in out["history"]):
        return out
    row = review_with_grid(q, g, s, pos, ctrl["pitch"], seed)
    out.update(review=row, after=geometry(pos["boxes"]))
    if not row["errors"]:
        check = measure(pr, i, row["plan"])
        out.update(verified=not check["errors"], check=check, intent=i)
    return out


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    name, axes, radius, budget, *labels = sys.argv[1:]
    target = ROOT07 / name
    target.mkdir()
    for label in labels:
        res = trial(label, axes, int(radius), float(budget))
        write(target / (label + ".json"), res)
        summary = [(x["status"], x["seconds"]) for x in res["history"]]
        message = f"{name} {label} {summary} {res['verified']} " + str(
            res.get("review", {}).get("errors", [])[:4]
        )
        print(message, flush=True)
        log(message)
