"""Ground floor only. Sector search and all reviews use the same issued geometry."""

from copy import deepcopy

import shapely as sh

from tools.layout12.generate import options
from tools.layout12.review import audit
from tools.layout14.check import inspect
from tools.layout14.city import move
from tools.layout14.framework import certify
from tools.layout14.paths import clearance_paths
from tools.layout_geometry.audit import fingerprint

from .analyst import program
from .blocks import assemble
from .detail import arrange
from .review import examine, frozen
from .topology import organize


def evaluate(case, org, pitch):
    c = deepcopy(case)
    c["project"]["layout_site"]["entrance_anchors"] = deepcopy(org["entrances"])
    centres = c["centres"]
    rows, pins, banks = assemble(c, org, pitch)
    c["centres"] = centres
    current = certify(c, rows)
    choices = options(current, rows)
    if not choices:
        raise ValueError("No feasible placement")

    def penalty(option):
        loss, turn, dx, dy = option
        placed, _ = move(rows, [], dx, dy, turn)
        for a in org["entrances"]:
            k = {"emergency": "urgent:door", "ambulance": "urgent:door", "inpatient": "transfer:door"}.get(
                a["role"]
            )
            if k and not a.get("proposed"):
                loss += 2 * sh.box(*next(r["box"] for r in placed if r["id"] == k)).distance(
                    sh.Point(a["point"])
                )
            if a.get("primary"):
                pt = sh.box(*next(r["box"] for r in placed if r["id"] == "windlock")).centroid
                normal = ((0, -1), (1, 0), (0, 1), (-1, 0))[turn]
                loss += 2.4 * abs(sum(n * (x - y) for n, x, y in zip(normal[::-1], pt.coords[0], a["point"])))
                loss += 7 * max(0, sum(n * (x - y) for n, x, y in zip(normal, pt.coords[0], a["point"])))
        return loss

    _, turn, x, y = min(choices, key=penalty)
    rows, pins = move(rows, pins, x, y, turn)
    params = {"form": org["form"], "pitch": pitch, "turn": turn, "dx": x, "dy": y}
    p = arrange(current, rows, pins, params)
    report = audit(current, p)
    check = inspect(current, p, report)
    errors = list(check["issues"])
    paths = {}
    if not errors:
        paths = clearance_paths(p, report)
        errors += paths["issues"]
    p.update(metrics=report["metrics"], issues=errors)
    p["digest"] = fingerprint(p)
    result = {
        "case": current,
        "organization": org,
        "plan": p,
        "banks": banks,
        "report": report,
        "check": check,
        "clearance": paths,
        "issues": errors,
        "ok": not errors,
    }
    errors.extend(frozen(case, current, org))
    if not errors:
        result["review"] = examine(result)
        errors.extend(result["review"]["issues"])
    result["ok"] = not errors
    return result


def generate(raw, form="ring", pitches=(8.4, 8.1, 8.7)):
    c = program(raw)
    return search(c, organize(c, form), pitches) | {"request": raw}


def search(c, org, pitches=(8.4, 8.1, 8.7)):
    trials = []
    chosen = None
    for pitch in pitches:
        try:
            r = evaluate(c, org, pitch)
        except ValueError as e:
            trials.append({"pitch": pitch, "ok": False, "issues": [str(e)]})
            continue
        trials.append({"pitch": pitch, "ok": r["ok"], "issues": r["issues"], "digest": r["plan"]["digest"]})
        if chosen is None or len(r["issues"]) < len(chosen["issues"]):
            chosen = r
        if r["ok"]:
            break
    if chosen is None:
        chosen = {"plan": None, "case": c, "ok": False, "issues": [i for t in trials for i in t["issues"]]}
    return dict(chosen, trials=trials)
