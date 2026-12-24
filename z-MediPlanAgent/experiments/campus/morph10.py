"""Layout-only, fixed 09 medium 86 room offline test. No model clients."""

from pathlib import Path
import json, sys, time, datetime
from hashlib import sha256


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise PermissionError("offline study")


if __name__ == "__main__":
    sys.addaudithook(offline)
from layout_engine.form_intent import formulate, public_network
from layout_engine.layer_search import reserve
from layout_engine.joint_search import solve
from layout_engine.validation import measure, fingerprint
from layout_engine.floor_concept import owner
import networkx as nx

W = Path(__file__).resolve().parents[2] / "workspace/acceptance/10-1224"


def log(msg):
    with (W / "progress.md").open("a", encoding="utf8") as fp:
        fp.write(f"{datetime.datetime.now()} {msg}\n")


def load(path):
    return json.loads((W / path).read_bytes())


def write(path, v):
    with (W / path).open("x", encoding="utf8") as fp:
        json.dump(v, fp, ensure_ascii=False)


STREET = dict(
    axes={"TRIAGE": [0, 2], "CLIN": [1, 1.5]},
    before=[["MAIN", "TRIAGE", 0], ["TRIAGE", "CLIN", 0]],
    depth={"TRIAGE": [1, 3], "CLIN": [0, 3]},
    plate=[["TRIAGE", 1, 5]],
)
COURT = dict(
    axes={"TRIAGE": [0, 1], "PHARM": [0, 1], "CLIN": [1, 1], "MAIN": [1, 1]},
    before=[["MAIN", "CLIN", 0], ["PHARM", "TRIAGE", 1]],
    connections=[["CLIN", "PHARM"]],
    court=dict(fronts=["MAIN", "TRIAGE", "CLIN", "PHARM"], min=7.6, max=13),
    depth={"TRIAGE": [1, 3], "CLIN": [0, 3]},
    plate=[["TRIAGE", 1, 5]],
)
CASES = dict(base=None, street=STREET, court=COURT)


graph_only = dict(connections=COURT["connections"])
loop = graph_only | dict(court=COURT["court"])
CASES.update(
    loop=loop,
    link=graph_only,
    reverse=COURT | dict(before=[["MAIN", "CLIN", 0], ["TRIAGE", "PHARM", 1]]),
    rotated=dict(**loop, axes={k: [1 - v[0], v[1]] for k, v in COURT["axes"].items()}),
)


def cloister(points):
    nodes = dict(WALK=dict(name="院廊", short=3, rank=2), LINK=dict(name="联廊", short=3, rank=2))
    edge = list(zip(points, points[1:] + points[:1]))
    return dict(
        passages={k: v for k, v in nodes.items() if k in points},
        connections=[[a, b] for a, b in edge if a in nodes or b in nodes],
        court=dict(fronts=points, min=7.6, max=13),
    )


CASES.update(
    returnwalk=cloister(["MAIN", "TRIAGE", "CLIN", "WALK"]),
    eastcourt=cloister(["TRIAGE", "CLIN", "LINK", "WALK"]),
    westcourt=cloister(["MAIN", "TRIAGE", "LINK", "WALK"]),
    crosscourt=cloister(["MAIN", "PHARM", "LINK", "WALK"]),
    branch=dict(
        axes={"TRIAGE": [0, 2], "CLIN": [0, 2]},
        before=[["MAIN", "TRIAGE", 0]],
        depth={"TRIAGE": [1, 3], "CLIN": [1, 3]},
        plate=[["TRIAGE", 1, 4]],
    ),
    cross=dict(
        axes={"TRIAGE": [1, 1.5], "CLIN": [0, 2]},
        depth={"TRIAGE": [0, 3], "CLIN": [1, 3]},
        plate=[["TRIAGE", 0, 5]],
    ),
)


for choice in ("street", "branch", "cross", "westcourt", "eastcourt", "crosscourt"):
    CASES[choice + "_bay"] = CASES[choice] | dict(spans={key: 0.5 for key in ("B_STAFF", "B_LOG", "B_WASTE")})


# Different authored intentions. No centreline or room coordinates.
CASES["elbow"] = STREET | dict(
    before=[["MAIN", "TRIAGE", 0], ["CLIN", "TRIAGE", 1]], bands=[["TRIAGE", ["SU"], 1, 1]]
)
CASES["counter"] = CASES["elbow"] | dict(bands=[["TRIAGE", ["SU"], 1, -1]])
CASES["elbow_bay"] = CASES["elbow"] | dict(spans=CASES["branch_bay"]["spans"])
CASES["garden"] = CASES["eastcourt"] | dict(
    axes={"TRIAGE": [0, 1.5], "CLIN": [1, 1.5]},
    before=[["CLIN", "TRIAGE", 1]],
    depth={"CLIN": [0, 3]},
    plate=[["TRIAGE", 1, 5]],
)
CASES["porch"] = CASES["westcourt"] | dict(
    axes={"MAIN": [1, 1.5], "TRIAGE": [0, 1.5], "CLIN": [1, 1.5]},
    before=[["MAIN", "TRIAGE", 0]],
    depth={"TRIAGE": [1, 3]},
    plate=[["TRIAGE", 1, 5]],
)


CASES["pharmacy"] = CASES["counter"] | CASES["crosscourt"]
CASES["forecourt"] = CASES["counter"] | CASES["westcourt"]


def run(label, kind, mode, v=1):
    if (W / (label + ".json")).exists():
        raise FileExistsError(label)
    data = load("frozen.json")
    assert len(data["problem"]["rooms"]) == 86
    p = data["problem"]
    ctl = data["control"].copy()
    if kind.endswith("_cap"):
        ctl["all_turn_area"] = True
        kind = kind[:-4]
    base = data["options"][v]
    d = base if CASES[kind] is None else formulate(base, CASES[kind])
    assert all(d["sizes"][k] == z for k, z in base["sizes"].items())
    for k in ("pods", "preference", "access", "area_policy"):
        assert base[k] == d[k]
    net = public_network(d["graph"])
    out = dict(
        case=kind,
        mode=mode,
        variant=v,
        control=ctl,
        source=fingerprint(data),
        graph=fingerprint(d["graph"]),
        prior=fingerprint(d["preference"]),
        links=list(net.edges()),
        paths=list(nx.all_simple_paths(net, "MAIN", "CLIN")),
        concept=d["concept"],
    )
    start = time.perf_counter()
    if mode == "macro":
        coarse, units = reserve(d["effective"], d["graph"], d["sizes"], d["concept"], ctl)
        out.update(coarse=coarse, errors=[] if "state" in coarse else [coarse["status"]])
    elif mode == "detail":
        row = solve(p, d, ctl)
        coarse = row["search"]["coarse"]
        out.update(coarse=coarse, result=row, errors=row["errors"])
        if not row["errors"]:
            check = measure(p, row["intent"], row["plan"])
            assert not check["errors"] and fingerprint(check) == fingerprint(row["check"])
    else:
        raise ValueError(mode)
    out["seconds"] = round(time.perf_counter() - start, 3)
    write(label + ".json", out)
    msg = f"{label} {mode} 变体{v}，公共通路{len(out['paths'])}，粗排 {coarse['status']}，{out['seconds']}s，错误{out['errors'][:3]}。"
    log(msg)
    print(msg, flush=True)


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        label, kind, mode, v = arg.split(":")
        run(label, kind, mode, int(v))
