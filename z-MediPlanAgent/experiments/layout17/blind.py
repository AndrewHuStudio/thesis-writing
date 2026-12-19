"""Predeclared holdout. Use a local hospital brief drawing, never an inferred hospital footprint."""

import json
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import shapely as sh
from shapely.affinity import translate

from core.workspace import ROOT
from experiments.layout12.commissions import region
from experiments.layout14.batch import read, write

from .batch import execute
from .survey import BASE

SOURCES = {
    "Untitled.3dm": "a563621cb89b77c862c5ecf676007ae74dc11820d98399cf7ca5f84f80d0f3b5",
    "测试.3dm": "93f4f71b6bf9de1efa4d853fefa49ff1bfd83d7b538ca14139149bbcb594b17a",
}
CONFIG = {"samples": 4, "budget": 12, "limit": 12, "seed": 0}
RULE = "Closed metric outlines, largest outside, largest contained second if available. Otherwise a 5 m hypothetical inset. Single assumed gate at midpoint of longest segment. Do not modify the engine after opening."


def file_hashes():
    files = [BASE / "prior.json", BASE.parent / "layout16/cohort.json", Path(__file__).resolve()]
    for pat in ("tools/layout*/*.py", "experiments/layout17/batch.py", "experiments/layout17/cases.py"):
        files.extend(ROOT.glob(pat))
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def freeze():
    for k, v in SOURCES.items():
        assert sha256((ROOT.parent / "b-任务书" / k).read_bytes()).hexdigest() == v
    with (BASE / "freeze.json").open("x", encoding="utf8") as f:
        json.dump(
            {
                "time": datetime.now(UTC).isoformat(),
                "hashes": file_hashes(),
                "sources": SOURCES,
                "config": CONFIG,
                "procedure": RULE,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )


def verify():
    locked = read(BASE / "freeze.json")
    if locked["hashes"] != file_hashes() or locked["config"] != CONFIG:
        raise ValueError("Engine or holdout protocol changed")


def survey():
    verify()
    sys.path.insert(0, str(ROOT / "workspace/temp/layout17lib"))
    import rhino3dm as rh

    outlines = []
    for k, v in SOURCES.items():
        path = ROOT.parent / "b-任务书" / k
        if sha256(path.read_bytes()).hexdigest() != v:
            raise ValueError("Changed holdout")
        doc = rh.File3dm.Read(str(path))
        if doc.Settings.ModelUnitSystem != rh.UnitSystem.Meters:
            continue
        for obj in doc.Objects:
            g = obj.Geometry
            if not isinstance(g, rh.PolylineCurve) or not g.IsClosed:
                continue
            poly = sh.Polygon([(g.Point(i).X, g.Point(i).Y) for i in range(g.PointCount)])
            if poly.is_valid and poly.area > 300:
                outlines.append((k, poly))
    outlines.sort(key=lambda t: -t[1].area)
    print([(k, len(p.exterior.coords), round(p.area, 2)) for k, p in outlines])
    key, lot = outlines[0]
    x, y, *_ = lot.bounds
    inner = next(
        (
            p
            for name, p in outlines
            if name == key and p.area < 0.999 * lot.area and lot.covers(p) and p.area > 0.3 * lot.area
        ),
        None,
    )
    rule = "nested polylines" if inner is not None else "assume 5 m"
    if inner is None:
        inner = lot.buffer(-5, join_style="mitre")
    lot, inner = [translate(p, -x, -y) for p in (lot, inner)]
    edges = [sh.LineString([a, b]) for a, b in zip(list(lot.exterior.coords), list(lot.exterior.coords)[1:])]
    gate = max(edges, key=lambda a: a.length).centroid
    request = {
        "boundary": region([list(t) for t in list(lot.exterior.coords)[:-1]]),
        "buildable_areas": [region([list(t) for t in list(inner.exterior.coords)[:-1]])],
        "entrance_anchors": [list(gate.coords[0])],
    }
    info = {
        "opened": datetime.now(UTC).isoformat(),
        "rule": rule,
        "source": key,
        "version": rh.__version__,
        "area": lot.area,
        "buildable": inner.area,
        "request": request,
    }
    print(info)
    write(BASE / "holdout.json", info)


def run():
    verify()
    execute("holdout", [("Blind", read(BASE / "holdout.json")["request"], CONFIG)], 1)


if __name__ == "__main__":
    {"freeze": freeze, "survey": survey, "run": run}[sys.argv[1]]()
