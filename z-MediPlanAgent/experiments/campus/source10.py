"""Regenerate only the frozen inputs and label-only hashes, read-only."""

from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import sys, json
from experiments.campus.audit09 import history
from tools.group_brief import BRIEF, ORG, STUDY
from agents.layer_design import variants
from layout_engine.brief_grid import prepare
from layout_engine.validation import fingerprint
from experiments.campus.campaign09 import offline, setup


def verify():
    w = Path("workspace/acceptance/10-1224")
    old = w.parent / "09-1224"

    def read(p):
        return json.loads(p.read_bytes())

    setup()
    sys.addaudithook(offline)
    label, rev = "medium", 1
    f = old / label / "2"
    h = history(f)
    s = h[STUDY, rev]
    b = h[BRIEF, 1]
    o = h[ORG, rev]["intent"]
    p = b["problem"]
    ctl = s["trials"][0]["control"] | dict(brief09=True, estimate_groups=True)
    ledger = read(f / "ledger.json")
    assert sha256((f / "project.sqlite3").read_bytes()).hexdigest() == ledger["database"]
    a = {}
    for tag in ("cluster", "street", "hall", "lanes", "plate"):
        i = deepcopy(o)
        i["pattern"] = i["typology_review"]["pattern"] = tag
        options = []
        for dd, ev in variants(i, b):
            prepare(dd)
            options.append(dd)
        a[tag] = [
            {k: fingerprint(x[k]) for k in ["graph", "concept", "sizes", "pods", "preference"]}
            for x in options
        ]
    assert len(set(fingerprint(x) for x in a.values())) == 1
    assert all(d["graph"] == v["solver"]["compiled"] for d, v in zip(options, s["search"]))

    payload = dict(
        problem=p, control=ctl, options=options, source=ledger["database"], binding=o["binding"], revision=rev
    )
    assert fingerprint(a) == fingerprint(read(w / "label-contrast.json"))
    assert fingerprint(payload) == fingerprint(read(w / "frozen.json"))
    assert len(s["trials"]) > 0
    print(len(p["rooms"]), len(p["trips"]), ctl, fingerprint(payload))


if __name__ == "__main__":
    verify()
