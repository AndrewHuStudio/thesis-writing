"""Freeze before reading any test floor. Transfer observed demand only, never target coordinates."""

import sys
from collections import defaultdict

from experiments.layout11.survey import inputs, load_case
from experiments.layout14.precedent import SURVEY, SURVEY_HASH
from tools.layout12.priors import SPLITS_SHA
from tools.layout18.knowledge import SNAPSHOT
from tools.layout18.relations import RUN_SHA

from .batch import BASE, ROOT, CONTROL, digest, problems, program, read, run, write
from .predict import populate

FREEZE = BASE / "freeze.json"


def manifest():
    hashes = {}
    for folder in ("tools", "experiments"):
        for path in (ROOT / folder).glob("layout*/*.py"):
            if (folder == "tools" and path.name != "agents.py") or path.name in (
                "batch.py",
                "cases.py",
                "holdout.py",
                "predict.py",
                "predict_worker.py",
            ):
                hashes[path.relative_to(ROOT).as_posix()] = digest(path)
    return {
        "source": hashes,
        "sample": "all 12 test drawings, supported shared hosts",
        "split": SPLITS_SHA,
        "snapshot": SNAPSHOT,
        "run": RUN_SHA,
        "survey": SURVEY_HASH,
        "arms": ["semantic", "full"],
        "budget": CONTROL,
    }


def groups(plan):
    # Restrict the task to clusters with explicit direct access from a hall or corridor.
    nodes = {r["id"]: r for r in plan["objects"]}
    selected = sorted(
        k
        for k, r in nodes.items()
        if r["zone"] == "Z02"
        and r["scope"] == "outpatient"
        and r["kind"] == "consultation"
        and r["eligible"]
        and r["level"] == "room"
    )
    choices = defaultdict(list)
    for a, b in plan["edges"]["access"]:
        for room, host in ((a, b), (b, a)):
            if room in selected and nodes[host]["kind"] in ("hall", "corridor"):
                choices[room].append(host)
    hosts = defaultdict(list)
    excluded = []
    for k in selected:
        if len(choices[k]) == 1:
            hosts[choices[k][0]].append(k)
        else:
            excluded.append(k)
    return dict(sorted(hosts.items())), excluded


def transfer(name):
    if read(FREEZE) != manifest() or digest(SURVEY) != SURVEY_HASH:
        raise ValueError("Holdout study is frozen")
    samples, access, zones, split, info = inputs()
    assert info["sources"]["splits.json"] == SPLITS_SHA
    plans = {r["id"]: r for r in read(SURVEY)}
    audit = {}
    jobs = []
    for sample in samples:
        code = sample["sample_id"]
        if split[code] != "test":
            continue
        p = plans[code]
        assert p["split"] == "test"
        load_case(sample, access[code], zones[code])
        clusters, ambiguous = groups(p)
        demand = {"诊组" + str(i + 1): len(keys) for i, keys in enumerate(clusters.values())}
        rec = audit[code] = {
            "title": p["title"],
            "floor": p["floor"],
            "files": sample["files"],
            "clusters": clusters,
            "unassigned": ambiguous,
            "counts": demand,
        }
        if not 1 <= len(demand) <= 4 or max(demand.values()) > 12:
            rec["status"] = "no_unique_host_or_outside_one_to_four_units_of_at_most_twelve"
            continue
        # The standard plot is intentionally independent of the drawing. Auxiliary areas are inferred.
        raw = {
            "id": "transfer-" + code,
            "project": problems()["Medium"]["project"],
            "departments": demand,
            "scope": "ground",
            "floors": 1,
            "pharmacy": True,
            "imaging": False,
            "lab": False,
            "acute": False,
            "inpatient": False,
        }
        site = raw["project"]["layout_site"]
        site["entrance_anchors"] = site["entrance_anchors"][:1]
        rec["status"] = "commission"
        for arm in read(FREEZE)["arms"]:
            jobs.append((arm + "-" + code, raw, arm, CONTROL))
    assert len(audit) == 12
    path = BASE / (name + "-sources.json")
    if path.exists():
        raise FileExistsError(path)
    write(path, {"source": info, "plans": audit})
    print({k: t["counts"] for k, t in audit.items()}, flush=True)
    populate({key: program(raw) for key, raw, arm, _ in jobs if arm == "full"}, models=["Frequency"])
    run(name, jobs, workers=6)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        if FREEZE.exists():
            raise FileExistsError(FREEZE)
        write(FREEZE, manifest())
        print(digest(FREEZE))
    else:
        transfer(sys.argv[1])
