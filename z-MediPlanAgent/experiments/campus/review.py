"""Offline, read only completed deliveries. Preserve decisions separately from the atlas."""

import json
import sys
import platform
from importlib.metadata import version

from core.store import Store
from layout_engine.gardens import exposure
from layout_engine.validation import geometry_id
from layout_engine.weave import detail
from tools.group_brief import BRIEF, ORG, STUDY, FLOOR
from .audit import check
from .run import DATA


def review(size, batch):
    folder = DATA / batch
    record = check(batch, size)
    store = Store(folder / (size + ".sqlite3"))
    values = store.read([BRIEF, ORG, STUDY, FLOOR])
    info = record["info"]
    recomputed = detail(record["project"], record["intent"], info["control"])
    if (
        geometry_id(recomputed) != info["selected"]["geometry_sha256"]
        or recomputed["courts"] != record["plan"]["courts"]
    ):
        raise ValueError("geometry replay mismatch")
    history = []
    for rev in range(1, values[STUDY][0] + 1):
        study = store.read_revision(STUDY, rev)[0]
        history.append(
            dict(
                revision=rev,
                organization=study["sources"][ORG],
                decision=study["decision"],
                feedback=study["report"],
            )
        )
    record["review"] = dict(
        input=info["project_digest"],
        seed=0,
        python=platform.python_version(),
        packages={name: version(name) for name in ("ortools", "shapely", "networkx")},
        replay=geometry_id(recomputed),
        metrics=exposure(record["plan"]),
        decisions={k: r["decision"] for k, (_, r) in values.items()},
        criteria=values[BRIEF][1]["criteria"],
        history=history,
        revision={k: n for k, (n, _) in values.items()},
    )
    file = folder / (size + ".review.json")
    serialized = json.dumps(record, ensure_ascii=False)
    if file.exists():
        if json.loads(file.read_bytes()) != json.loads(serialized):
            raise ValueError("stored review differs")
    else:
        with file.open("x", encoding="utf8") as f:
            f.write(serialized)
    print(batch, size, info["mean"], record["review"]["metrics"], flush=True)


if __name__ == "__main__":
    for spec in sys.argv[1:]:
        review(*spec.split("="))
