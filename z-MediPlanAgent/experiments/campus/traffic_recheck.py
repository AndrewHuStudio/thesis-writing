"""Replay a measured offline result through the same publication and stale checks."""

from contextlib import closing
import json
import sqlite3
import sys
from core.workspace import ACCEPTANCE
from core.store import Store
from core.tools import ToolError
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR, make
from tools.group_design import handoff, select, ARTIFACTS
from tools.cluster import review, choose, REVIEW
from layout_engine.validation import fingerprint, measure
from layout_engine.study import summary
from .run import frozen


class ReadOnly(Store):
    def __init__(self, path):
        self.path = path

    def connection(self):
        uri = self.path.resolve().as_uri() + "?mode=ro&immutable=1"
        return closing(sqlite3.connect(uri, uri=True))


def exercise(folder, name):
    for batch, size in [("permissions", "M"), ("revision", "L")]:
        path = ACCEPTANCE / "sites-1223" / batch / (size + ".sqlite3")
        evidence = handoff(ReadOnly(path))
        print(size, "historical", evidence["floor"]["delivery"]["geometry_sha256"])
    target = folder / (name + ".sqlite3")
    if target.exists():
        raise FileExistsError(target)
    store = Store(target)
    p = frozen("M")
    store.seed({PROJECT: p})
    d = json.loads((folder / "finalM.json").read_bytes())
    o = dict(
        version="traffic/1",
        graph=d["graph"],
        sizes=d["sizes"],
        project=fingerprint(p),
        claims=[{k: e[k] for k in ("id", "type", "a", "b")} for e in d["graph"]["relations"]],
        review=[],
    )
    plan = d["result"]["plan"]
    check = measure(p, o, plan)
    assert not check["errors"]

    def commit(key, v, expected=0):
        store.commit(
            key + str(expected),
            key=key,
            expected_revision=expected,
            value=v,
            dependencies=ARTIFACTS[key].dependencies,
        )

    brief = make({PROJECT: 1}, problem=p, decision="offline")
    commit(BRIEF, brief)
    organization = make({PROJECT: 1, BRIEF: 1}, intent=o, decision="offline")
    commit(ORG, organization)
    trial = dict(plan=plan, metrics=summary(check), errors=[])
    study = make(
        {PROJECT: 1, BRIEF: 1, ORG: 1}, intent=o, base=0, edit=0, trials=[trial], decision="offline"
    )
    commit(STUDY, study)
    commit(STUDY, study | dict(trials=[dict(errors=["test failure"]), trial]), 1)
    args = dict(study_revision=2, candidate=2, expected_revision=0, decision="offline")
    assert len(review(args, store.read)["verified"]) == len(o["claims"])
    for invalid in [
        args | dict(study_revision=1),
        args | dict(candidate=1),
        args | dict(expected_revision=1),
    ]:
        try:
            select(invalid, store.read)
        except ToolError as exc:
            print("rejected", exc.code)
        else:
            raise AssertionError("invalid publication")
    report = review(args, store.read)
    store.commit(
        "review1",
        key=REVIEW.publishes,
        expected_revision=0,
        value=report,
        dependencies=lambda v: list(v["sources"].items()),
    )
    chosen = choose(args, store.read)
    commit(FLOOR, chosen)
    result = handoff(store)
    assert result["check"] == check and result["floor"]["plan"] == plan
    print("offline", chosen["delivery"])
    commit(ORG, organization, 1)
    assert store.describe([FLOOR])[FLOOR][2]
    try:
        handoff(store)
    except ToolError as exc:
        print("invalidated", exc.code)
    else:
        raise AssertionError("stale handoff")


if __name__ == "__main__":
    exercise(ACCEPTANCE / sys.argv[1], sys.argv[2])
