"""Isolated 10B campaign. Frozen room data only, never a saved solution."""

import sys, time, json, datetime
from .morph10 import CASES, offline, W as ROOT

from pathlib import Path


def guard(event, args):
    if event == "open" and isinstance(args[0], str):
        k = Path(args[0])
        if k.suffix in {".sqlite3", ".db"}:
            raise PermissionError("No project store in cold search")
        if k.suffix == ".json" and not any(ch in str(args[1]) for ch in "wax"):
            if (
                any(part in ("09-1224", "10-1224", "10B-1224") for part in k.parts)
                and k.resolve() != (ROOT / "frozen.json").resolve()
            ):
                raise PermissionError("Only the frozen study input is permitted")


if __name__ == "__main__":
    sys.addaudithook(offline)
    sys.addaudithook(guard)
from layout_engine.form_intent import formulate, public_network
from layout_engine.joint_search import solve
from layout_engine.validation import fingerprint, measure
import networkx as nx

W = ROOT.parent / "10B-1224"


def log(msg):
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.datetime.now()) + " " + msg + "\n")
    print(msg, flush=True)


def run(label, key, policy):
    file = W / (label + ".json")
    assert not file.exists() and file.parent == W and label.isalnum()
    data = json.loads((ROOT / "frozen.json").read_bytes())
    base = data["options"][1]
    d = formulate(base, CASES[key]) if CASES[key] else base
    ctl = data["control"].copy()
    if policy != "baseline":
        ctl["branch_policy"] = policy
    assert len(data["problem"]["rooms"]) == 86
    assert all(d[k] == base[k] for k in ("pods", "preference", "access", "area_policy"))
    assert all(d["sizes"][k] == v for k, v in base["sizes"].items())
    assert "boxes" not in d and "plan" not in d
    net = public_network(d["graph"])
    out = dict(
        case=key,
        mode="detail",
        variant=1,
        control=ctl,
        source=fingerprint(data),
        graph=fingerprint(d["graph"]),
        prior=fingerprint(d["preference"]),
        links=list(net.edges()),
        paths=list(nx.all_simple_paths(net, "MAIN", "CLIN")),
        concept=d["concept"],
    )
    start = time.perf_counter()
    row = solve(data["problem"], d, ctl)
    out.update(
        result=row,
        coarse=row["search"]["coarse"],
        errors=row["errors"],
        seconds=round(time.perf_counter() - start, 3),
    )
    if not row["errors"]:
        check = measure(data["problem"], row["intent"], row["plan"])
        assert not check["errors"] and fingerprint(check) == fingerprint(row["check"])
        assert len(check["legs"]) == len(data["problem"]["trips"]) == 9
        assert not row["search"]["operations"]["issues"] and not row["search"]["site_check"]["alerts"]
    with file.open("x", encoding="utf8") as fp:
        json.dump(out, fp, ensure_ascii=False)
    log(
        f"{label} {key} {policy}，{out['seconds']}s，粗排 {out['coarse']['status']}，整层 {out['errors'][:3] or row['check']['plan_id'][:20]}"
    )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        run(*arg.split(":"))
