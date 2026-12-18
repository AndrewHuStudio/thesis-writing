"""Freeze before sampling. Identical program, fixed old and opt-in new generator."""

from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from secrets import token_hex
import sys

from experiments.layout07bf.holdout import snapshot, construct
from experiments.layout07bf.run import experiment, write, get
from experiments.layout07bf.audit import inspect_trial
from tools.layout_geometry.audit import fingerprint
from tools.layout_units import service_project
from . import OUT, ROOT
from .program import fifty, job
from .measure import measure

STRATA = [
    (2, 1, "plain"),
    (2, 2, "skew"),
    (2, 3, "cut"),
    (3, 1, "arc"),
    (3, 3, "plain"),
    (3, 2, "cut"),
    (4, 3, "courts"),
    (5, 3, "skew"),
]
PROTOCOL = "Compare each first ranked issue. Keep all failures. Report 4+ door-wall runs, convex coverage, ranks and walks separately. No retuning after draw."


def files():
    data = snapshot()
    for p in [*ROOT.glob("experiments/layout08/*.py"), ROOT / "tests/test_layout08.py"]:
        if p.stem not in ("atlas", "package", "report"):
            data[p.relative_to(ROOT).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return data


def lock(folder, mode):
    folder.mkdir(parents=True, exist_ok=False)
    frozen = files()
    write(
        folder / "lock.json",
        dict(
            source=fingerprint(frozen),
            files=frozen,
            mode=mode,
            strata=STRATA if mode != "dev" else None,
            python=sys.version,
            versions={k: version(k) for k in ("shapely", "numpy", "ortools", "networkx")},
            time=datetime.now(timezone.utc).isoformat(),
            protocol=PROTOCOL,
        ),
    )
    if mode == "replay":
        seed = get(OUT / "independent" / "seed.json")["value"]
        inputs = get(OUT / "independent" / "inputs.json")
        assert fingerprint(inputs) == get(OUT / "independent" / "seed.json")["inputs"]
    elif mode == "holdout":
        seed = token_hex(20)
        inputs = {f"X{i:02}": construct(seed + str(i), s) for i, s in enumerate(STRATA, 1)}
    else:
        seed = None
        inputs = {"F": fifty(), **{k: job(k) for k in ("D", "T", "M", "N", "L", "XL")}}
    write(folder / "inputs.json", inputs)
    write(
        folder / "seed.json",
        dict(value=seed, time=datetime.now(timezone.utc).isoformat(), inputs=fingerprint(inputs)),
    )


def verify(folder):
    case = get(folder / "input.json")
    options = get(folder / "options.json")
    assert options["source_sha256"] == fingerprint([case["project"], case["brief"]])
    first = options["comparison"]
    info = dict(
        eligible=len(first),
        attempts=len(options["journal"]["attempts"]),
        elapsed=round(get(folder / "result.json")["elapsed_s"], 2),
        program=sum(t["count"]["value"] for t in case["brief"]["rooms"]),
    )
    if not first:
        assert not (folder / "r01.json").exists()
        return info
    record = get(folder / "r01.json")
    assert record["metrics"] == first[0]
    measured = inspect_trial(case, record)
    record["units"] = service_project(case["project"], case["brief"])["waiting_units"]
    m = measure(case, record)
    write(folder / "audit.json", dict(recheck=measured, independent=m))
    return dict(
        info,
        **m,
        **{
            k: measured[k]
            for k in (
                "candidate",
                "longest_m",
                "median_m",
                "traffic_share",
                "direct_hall",
                "staff",
                "equipment",
                "fit",
                "openings",
                "area_error",
                "through",
                "shortest_door",
                "cost",
                "external_clinics",
                "exterior_approach_m",
                "extended",
                "instances",
                "geometry",
            )
            if k in measured
        },
    )


def run(task):
    path, label, engine = task
    group = path / label / engine
    case = deepcopy(get(path / "inputs.json")[label])
    if engine == "08":
        case["project"]["joint_program"]["generator"] = "layout08"
    assert get(path / "lock.json")["source"] == fingerprint(files())
    if not (group / "result.json").exists():
        experiment(group, case, all_candidates=(label == "F"))
    assert get(group / "input.json") == case
    row = verify(group)
    if label == "F":
        for n in range(2, row["eligible"] + 1):
            inspect_trial(case, get(group / f"r{n:02}.json"))
    write(group / "readout.json", row)
    print(label, engine, row.get("longest_m"), row.get("row4"), row["elapsed"], flush=True)


def summarize(path):
    data = {}
    for k in get(path / "inputs.json"):
        data[k] = {e: get(path / k / e / "readout.json") for e in ("07", "08")}
        a, b = [get(path / k / e / "input.json") for e in ("07", "08")]
        assert b["project"]["joint_program"].pop("generator") == "layout08" and a == b
    assert get(path / "lock.json")["source"] == fingerprint(files())
    write(path / "paired.json", data)


if __name__ == "__main__":
    path = OUT / sys.argv[1]
    if not path.exists():
        lock(path, sys.argv[2])
    keys = list(get(path / "inputs.json"))
    tasks = [(path, k, e) for k in keys for e in ("07", "08")]
    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(run, tasks))
    summarize(path)
