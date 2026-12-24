"""Read-only replay of the original Layout tool using an explicitly supplied local redesign solver."""

import json
import sqlite3
import sys
from contextlib import closing
from functools import partial
from hashlib import sha256

from agents.layer_design import study
from layout_engine.form_refit import refine
from layout_engine.programme_area import policy
from layout_engine.validation import measure, fingerprint
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
from .form_probe import source, profile, log
from .form_sources import ROOT07, ORIGINAL
from .scale_run import local_env, offline, load, write


def replay(label, axes="0101", radius=125, budget=0.82):
    project, prior, seed = source(label)
    receipt = load(ORIGINAL / "matrix.json")[label]
    dbfile = ORIGINAL / label / ("project.sqlite3" if label == "large" else "repair/project.sqlite3")
    digest = sha256(dbfile.read_bytes()).hexdigest()
    if digest != receipt["db"] or dbfile.with_name(dbfile.name + "-wal").exists():
        raise ValueError("unsealed source")
    with closing(sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        history = {
            (k, n): json.loads(v) for k, n, v in db.execute("select key,revision,value from artifact_revisions")
        }
    n = receipt["versions"][STUDY]
    s = history[STUDY, n]
    revision = s["sources"][ORG]
    org = history[ORG, revision]
    original = org["intent"]
    assert history[PROJECT, 1] == project and s["trials"][0]["control"]["seed"] == seed
    assert original["binding"] == receipt["source_binding"]
    assert original["binding"] == fingerprint({k: v for k, v in original.items() if k != "binding"})
    for key in ("building", "gates", "scopes", "assignments", "review", "typology_review", "prior_receipt"):
        if original[key] != prior["intent"][key]:
            raise ValueError("changed " + key)
    i = {k: v for k, v in original.items() if k != "binding"}
    i["area_policy"] = policy(project)
    org = org | dict(intent=i | dict(binding=fingerprint(i)))
    data = {
        PROJECT: (1, project),
        BRIEF: (org["sources"][BRIEF], history[BRIEF, org["sources"][BRIEF]]),
        ORG: (revision, org),
        STUDY: (n - 1, history.get((STUDY, n - 1))),
        FLOOR: (0, None),
    }

    def read(keys):
        return {k: data[k] for k in keys}

    args = dict(organization_revision=revision, seed=seed, decision=s["decision"])
    stats = profile()
    solver = partial(refine, prior=prior, profile=stats, axes=axes, radius=radius, budget=budget)
    result = study(args, read, solver=solver)
    trial = result["trials"][0]
    record = dict(
        phase="offline Layout redesign / no selection",
        database=digest,
        project=receipt["project"],
        label=label,
        source_binding=original["binding"],
        source_plan=receipt["geometry"],
        profile=stats,
        axes=axes,
        local_policy_added="area_policy" not in original,
        study=result,
    )
    if not trial["errors"]:
        check = measure(project, result["intent"], trial["plan"])
        assert not check["errors"] and fingerprint(check) == fingerprint(trial["check"])
        assert result["intent"]["graph"] == prior["intent"]["graph"]
        record.update(
            geometry=check["plan_id"], room_count=len(project["rooms"]), trip_count=len(project["trips"])
        )
    assert digest == sha256(dbfile.read_bytes()).hexdigest()
    return record


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    folder, *labels = sys.argv[1:]
    if not folder.isalnum():
        raise ValueError("new batch name required")
    dest = ROOT07 / folder
    dest.mkdir()
    for label in labels or ["small", "medium", "large"]:
        if label not in {"small", "medium", "large"}:
            raise ValueError("unknown brief")
        result = replay(label)
        write(dest / (label + ".json"), result)
        report = result["study"]["report"][0]
        message = (
            f"{folder} {label} {report['seconds']} s " + str(result.get("geometry") or report["attempts"])[:500]
        )
        print(message, flush=True)
        log(message)
