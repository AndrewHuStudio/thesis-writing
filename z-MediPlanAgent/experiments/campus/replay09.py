"""A same-graph rerun starts at the actual Layout tool without any previous geometry."""

import sys
from hashlib import sha256
from .campaign09 import setup, BATCH, load, write, log, offline
from .audit09 import history
from agents.brief_design import layout
from tools.group_brief import BRIEF, ORG, STUDY, PROJECT, FLOOR
from layout_engine.validation import measure, fingerprint


def rerun(label, rev, dest):
    folder = BATCH / label
    ledger = load(folder / "ledger.json")
    assert sha256((folder / "project.sqlite3").read_bytes()).hexdigest() == ledger["database"]
    snap = history(folder)
    study = snap[STUDY, rev]
    versions = study["sources"]
    o = snap[ORG, versions[ORG]]
    b = snap[BRIEF, versions[BRIEF]]
    seed = study["trials"][0]["control"]["seed"]

    def read(keys):
        return {k: (versions.get(k, 0), snap.get((k, versions.get(k, 0)))) for k in keys}

    result = layout(dict(organization_revision=versions[ORG], seed=seed, decision=study["decision"]), read)
    assert result["intent"]["binding"] == o["intent"]["binding"]
    result["replay"] = dict(
        source=ledger["database"], source_study=rev, seed=seed, formal=False, upstream=o["intent"]["binding"]
    )
    t = result["trials"][0]
    if not t["errors"]:
        ck = measure(b["problem"], result["intent"], t["plan"])
        assert not ck["errors"] and fingerprint(ck) == fingerprint(t["check"])
    write(folder / dest, result)
    log(
        f"{label} 组织 r{versions[ORG]} 仅离线同种子重放 Layout，{dest}，{t['errors']}，{t['seconds']} 秒，不计选案。"
    )
    print(t["errors"], t["seconds"], flush=True)


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    label, rev, out = sys.argv[1:]
    rerun(label, int(rev), out)
