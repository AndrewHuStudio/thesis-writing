"""Freeze the solver and audit before drawing new sites. Compare first choices, including failures."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from secrets import token_hex
from shutil import copyfile
import sys

from experiments.layout07bf.holdout import construct
from experiments.layout07bf.run import get, write, experiment
from experiments.layout07bf.audit import inspect_trial, recheck
from experiments.layout08.bench import files as baseline
from tools.layout_geometry.audit import fingerprint
from . import OUT, ROOT
from .trial import old
from .check import audit, route_info

KNOWN = "F D N T X01 X03 X08 M L XL X07".split()
STRATA = [
    (2, 1, "plain"),
    (2, 2, "skew"),
    (2, 3, "cut"),
    (3, 1, "arc"),
    (3, 3, "cut"),
    (3, 2, "plain"),
    (4, 3, "courts"),
    (5, 3, "skew"),
    (6, 3, "arc"),
    (7, 3, "cut"),
]
PROTOCOL = (
    "Paired top-ranked issued plan. Keep all failures. First report 4 m and 8 m opposed "
    "bays, hull deficit, external perimeter excess, residual holes, interface share. "
    "Also report room schedule, fit, exposure, runs, clinical journeys, staff and traffic. "
    "Reuse historical issued Layout08 on known sites only. Never tune after draw."
)


def files():
    data = baseline()
    for p in [
        *ROOT.glob("experiments/layout09/*.py"),
        ROOT / "experiments/layout07bf/audit.py",
        ROOT / "tests/test_layout09.py",
    ]:
        if p.stem not in ("atlas", "report", "package", "plates"):
            data[p.relative_to(ROOT).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return data


def lock(folder, mode):
    known = mode == "known"
    inputs = {k: get(old(k) / "input.json") for k in KNOWN} if known else {}
    frozen = files()
    folder.mkdir(parents=True, exist_ok=False)
    write(
        folder / "lock.json",
        dict(
            source=fingerprint(frozen),
            files=frozen,
            mode=mode,
            strata=None if known else STRATA,
            python=sys.version,
            versions={k: version(k) for k in ("numpy", "shapely", "networkx", "ortools", "jsonschema")},
            time=datetime.now(timezone.utc).isoformat(),
            protocol=PROTOCOL,
        ),
    )
    seed = None
    if not known:
        seed = token_hex(20) if mode == "fresh" else get(OUT / "fresh/seed.json")["value"]
        inputs = {f"Y{i:02}": construct(seed + str(i), s) for i, s in enumerate(STRATA, 1)}
        if mode == "replay":
            assert inputs == get(OUT / "fresh/inputs.json")
    write(folder / "inputs.json", inputs)
    write(
        folder / "seed.json",
        dict(value=seed, inputs=fingerprint(inputs), time=datetime.now(timezone.utc).isoformat()),
    )


def verify(folder):
    c = get(folder / "input.json")
    opt = get(folder / "options.json")
    result = get(folder / "result.json")
    assert opt["source_sha256"] == fingerprint([c["project"], c["brief"]]) == result["source"]
    ranked = opt["comparison"]
    info = dict(
        program=sum(r["count"]["value"] for r in c["brief"]["rooms"]),
        eligible=len(ranked),
        attempts=len(opt["journal"]["attempts"]),
        elapsed=result["elapsed_s"],
    )
    if not ranked:
        assert not result["issues"] and not (folder / "r01.json").exists()
        return info
    record = get(folder / "r01.json")
    assert ranked[0] == record["metrics"]
    measured = inspect_trial(c, record)
    assert measured["geometry"] == result["issues"][0]["geometry"]
    a, s, paths = recheck(c, record)
    write(folder / "drawing.json", dict(assessment=a, service=s, paths=paths))
    m = audit(c, record)
    extra = route_info(record, s, paths)
    if folder.name == "09":
        shape = opt["alternatives"][measured["candidate"] - 1]["design"]["outline"]
        for field in ("slit1", "slit4", "slit8", "open", "inside", "hull_fill", "compact", "excess"):
            assert abs(m[field] - shape[field]) < 0.00001, (field, shape[field], m[field])
    write(folder / "audit.json", dict(independent=m, verified=measured, routes=extra))
    return {**info, **measured, **m, "detour": extra["detour"]}


def run(job):
    mode, k, ver = job
    folder = OUT / mode
    dest = folder / k / ver
    assert files() == get(folder / "lock.json")["files"]
    inputs = get(folder / "inputs.json")
    assert fingerprint(inputs) == get(folder / "seed.json")["inputs"]
    case = deepcopy(inputs[k])
    case["project"]["joint_program"]["generator"] = "layout" + ver
    if mode == "known" and ver == "08" and not dest.exists():
        dest.mkdir(parents=True)
        for name in ("input", "options", "calls", "issued", "result", "r01"):
            copyfile(old(k) / (name + ".json"), dest / (name + ".json"))
    if not (dest / "result.json").exists():
        experiment(dest, case, all_candidates=False)
    assert get(dest / "input.json") == case
    m = verify(dest)
    print(mode, k, ver, m["eligible"], m.get("slit8"), m.get("longest_m"), flush=True)
    return k, ver, m


def batch(mode):
    folder = OUT / mode
    if not folder.exists():
        lock(folder, mode)
    assert files() == get(folder / "lock.json")["files"]
    inputs = get(folder / "inputs.json")
    result = {k: {} for k in inputs}
    jobs = [(mode, k, v) for k in inputs for v in ("09", "08")]
    failures = []
    with ProcessPoolExecutor(5) as pool:
        active = {pool.submit(run, j): j for j in jobs}
        for f in as_completed(active):
            try:
                k, v, m = f.result()
                result[k][v] = m
                write(folder / "paired.json", result)
            except Exception as e:
                print(active[f], str(e), flush=True)
                failures.append(e)
    if failures:
        raise failures[0]
    assert files() == get(folder / "lock.json")["files"]


if __name__ == "__main__":
    for mode in sys.argv[1:]:
        assert mode in ("known", "fresh", "replay")
        batch(mode)
