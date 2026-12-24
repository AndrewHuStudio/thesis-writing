"""A bounded, geometry-only comparison on the two original 88-room revisions."""

import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from agents.layer_design import variants
from layout_engine.layer_search import solve
from layout_engine.validation import measure, fingerprint
from agents.scale_design import usage
from .layer_run import BATCH, log, load, write
from .scale_run import local_env, offline


def replay(folder):
    path = folder / "project.sqlite3"
    digest = sha256(path.read_bytes()).hexdigest()
    assert not path.with_name(path.name + "-wal").exists()
    assert digest == load(folder / "cold-failure.json")["database"]
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        states = {
            (k, rev): json.loads(v)
            for k, rev, v in db.execute(
                "select key,revision,value from artifact_revisions where key in ('ground_organization','ground_study','design_brief')"
            )
        }
    evidence = dict(kind="offline only", source=digest, revisions=[])
    # Keep both published designs. Compare one grouping per revision without changing room endpoints.
    for rev in [2, 1]:
        org = states["ground_organization", rev]
        s = states["ground_study", rev]
        assert s["sources"]["ground_organization"] == rev
        b = states["design_brief", org["sources"]["design_brief"]]
        p = b["problem"]
        design = org["intent"]
        assert design["binding"] == fingerprint({k: v for k, v in design.items() if k != "binding"})
        ctl = s["trials"][0]["control"]
        d, r = next(variants(design, b))
        assert r["units"] == s["report"][0]["attempts"][0]["units"]
        item = dict(
            revision=rev,
            original=s["report"],
            control=ctl,
            binding=design["binding"],
            organization=design,
            trial=r,
        )
        evidence["revisions"].append(item)
        row = solve(p, d, ctl | dict(estimate_groups=True))
        r.update(errors=row["errors"], seconds=row["seconds"], search=row["search"])
        print("geometry comparison", rev, r["errors"], r["seconds"], flush=True)
        log(
            f'88 间真实组织 r{rev} 同种子首分组，仅离线试算组团外包估算策略。状态 {r["errors"]}，用时 {r["seconds"]} 秒。'
        )
        if not row["errors"]:
            check = measure(p, row["intent"], row["plan"])
            assert not check["errors"] and fingerprint(check) == fingerprint(row["check"])
            r.update(
                usage=usage(check, p, b), candidate=dict(plan=row["plan"], intent=row["intent"], check=check)
            )
        write(folder / f"comparison-r{rev}.json", item)
    assert sha256(path.read_bytes()).hexdigest() == digest
    return evidence


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    folder = BATCH / "large"
    if any(folder.glob("comparison-*.json")):
        raise FileExistsError("comparison")
    replay(folder)
