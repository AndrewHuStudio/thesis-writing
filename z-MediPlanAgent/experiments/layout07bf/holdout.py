"""Prospective holdouts. Draw the seed AFTER the code and protocol have been written to disk."""

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from secrets import token_hex
from random import Random
from importlib.metadata import version
import sys
from shapely import Polygon
from shapely.affinity import rotate
from tools.layout_design import polygon, polygon_data
from tools.layout_geometry.audit import fingerprint
from .run import ROOT, write, get, experiment
from .cases import parcel, synthetic
from . import SOURCE


# Programme sizes and shape strata only. All dimensions, insets and anchors are drawn after locking.
STRATA = [
    (1, 1, "skew"),
    (2, 2, "arc"),
    (3, 3, "cut"),
    (4, 3, "plain"),
    (5, 3, "courts"),
    (6, 3, "skew"),
    (7, 3, "arc"),
    (8, 3, "cut"),
    (10, 3, "courts"),
    (3, 2, "arc"),
]


def snapshot():
    names = [
        p
        for d in ("core", "tools", "agents", "prompts")
        for p in (SOURCE / d).rglob("*")
        if p.suffix in (".py", ".json", ".md")
    ]
    names += [p for p in (SOURCE / "experiments").glob("layout0*.py")]
    names += [
        SOURCE / "experiments/layout07bf" / (n + ".py") for n in ("cases", "run", "holdout", "__init__")
    ]
    names += [SOURCE / "mediplan.py", SOURCE / "tests/test_layout07bf.py"]
    return {p.relative_to(SOURCE).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(names)}


def construct(seed, stratum):
    rng = Random(seed)
    n, gates, shape = stratum
    w = rng.randint(57 + 12 * n, 73 + 13 * n)
    h = rng.randint(62 + 7 * n, 77 + 8 * n)
    margin = rng.randint(4, 9)
    p = parcel(w, h, gates, shape, rng.uniform(-0.175, 0.175), margin, rng.uniform(0.16, 0.34))
    s = p["layout_site"]
    # Independent chamfer on a site corner. Keep the setback inside the property.
    trim = rng.uniform(0.4, 1.7) * margin
    red = Polygon([(0, 0), (w, 0), (w, h - trim), (w - trim, h), (0, h)])
    s["boundary"]["polygon"] = polygon_data(red)
    entries = s["entrance_anchors"]
    if gates >= 2:
        entries[1]["point"] = [rng.uniform(0.13, 0.46) * w, h]
    if gates >= 3:
        entries[2]["point"] = [rng.uniform(0.57, 0.89) * w, h]
    # A quarter turn changes the approach direction, never the room or area requirements.
    angle = rng.randrange(4) * 90
    from shapely import Point

    for row in [s["boundary"], *s["buildable_areas"], *p["fixed_objects"]]:
        row["polygon"] = polygon_data(rotate(polygon(row), angle, (0, 0)))
    for row in entries:
        row["point"] = list(rotate(Point(row["point"]), angle, (0, 0)).coords[0])
    data = synthetic(n, p, rng.randrange(3))
    spec = p["joint_program"]
    spec["hall_minima"] = {u["hall"]: u["minimum_seats"] for u in p.pop("waiting_units")}
    if rng.random() < 0.5:
        spec["mandatory_halls"] = [rng.choice(list(spec["hall_minima"]))]
    return data


def lock(dest):
    dest.mkdir(exist_ok=False, parents=True)
    files = snapshot()
    protocol = dict(
        files=files,
        source=fingerprint(files),
        strata=STRATA,
        python=sys.version,
        packages={k: version(k) for k in ("shapely", "networkx", "numpy", "ortools", "jsonschema")},
        created=datetime.now(timezone.utc).isoformat(),
        criterion="First run. Full inventory and all pre-existing gates, complete journeys, equipment "
        "and no unassigned closed holes. Publish and independently measure all eligible candidates. "
        "Do not exclude failed sites. No geometric tunings after sampling.",
    )
    write(dest / "lock.json", protocol)
    seed = token_hex(24)
    plans = {f"U{i:02}": construct(seed + str(i), s) for i, s in enumerate(STRATA, 1)}
    assert len({fingerprint(c["project"]["layout_site"]) for c in plans.values()}) == len(plans)
    write(
        dest / "seeds.json",
        dict(
            seed=seed,
            sampled=datetime.now(timezone.utc).isoformat(),
            hashes={k: fingerprint(v) for k, v in plans.items()},
        ),
    )
    write(dest / "inputs.json", plans)


def confirm(dest):
    protocol = get(dest / "lock.json")
    assert protocol["files"] == snapshot()
    recipe = get(dest / "seeds.json")
    data = get(dest / "inputs.json")
    for i, s in enumerate(STRATA, 1):
        key = f"U{i:02}"
        assert (
            fingerprint(data[key])
            == recipe["hashes"][key]
            == fingerprint(construct(recipe["seed"] + str(i), s))
        )
    return data


def single(job):
    dest, key, data = job
    assert snapshot() == get(dest / "lock.json")["files"]
    return experiment(dest / key, data)


if __name__ == "__main__":
    dest = ROOT / sys.argv[1]
    if not dest.exists():
        lock(dest)
    tasks = confirm(dest)
    with ProcessPoolExecutor(max_workers=5) as pool:
        futures = {
            k: pool.submit(single, (dest, k, v)) for k, v in tasks.items() if not (dest / k).exists()
        }
        for k, future in futures.items():
            print(k, len(future.result()["issues"]), flush=True)
    confirm(dest)
    assert all((dest / k / "result.json").is_file() for k in tasks)
