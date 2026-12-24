"""Fixed-intent offline comparison. No agent claims or historical plans as input."""

import json
from collections import Counter
from importlib.metadata import version
import sys
from statistics import mean

from layout_engine.openings import common
from layout_engine.packing import Conflict
from layout_engine.ranges import sections
from layout_engine.site import anchors
from layout_engine.validation import fingerprint, measure
from layout_engine.weave import detail
from tools.campus import gate_services
from tools.clinical import conditions, interfaces
from tools.weave import sizing_advice
from .run import DATA, frozen


def fixture(p):
    # The existing M ring regression load, derived solely from schedule order.
    keys = list(p["services"])
    cuts = [0, 2, 5, 7, 9, len(keys)]
    bands = [
        dict(units=keys[i:j], load="both", axis=50, centre="none", gap=0, gardens=[])
        for i, j in zip(cuts, cuts[1:])
    ]
    bands[1].update(gap=8, gardens=[dict(name="检验采光", axis=95)])
    rows, joins, wings = sections(p, dict(lobby=50, wings=[], bands=bands), sizing_advice(p))
    return dict(
        sections=rows,
        joins=joins,
        rays=wings,
        to={k: v[0] for k, v in gate_services(p).items() if k != "main"},
        groups=[],
        direct=[],
        **{k: k for k in anchors(p)},
    )


def scenarios(p, org, profile):
    # B tests the original solver's sensitivity to a change of semantics alone.
    yield "A", p, org
    typed = {k: r | dict(kind=profile["rooms"][k]["kind"]) for k, r in p["rooms"].items()}
    yield "B", dict(p, rooms=typed), org
    base = profile | dict(align="free", links=[], windows=[])
    neutral = {k: dict(kind="unknown", aspect=2.1) for k in p["rooms"]}
    yield "C", p, org | dict(care=base | dict(rooms=neutral))
    yield "D", p, org | dict(care=base)
    # Synthetic requirements are specific to this test only, never injected into agent runs.
    links = [
        dict(a=a, b=b, mode=m)
        for a, b, m in [("J02", "J03", "work"), ("J03", "J04", "supply"), ("G02", "G03", "return")]
    ]
    with_links = interfaces(p, base | dict(centre=True), links, ["J02"])
    yield "E", p, org | with_links
    yield "F", p, org | with_links | dict(care=with_links["care"] | dict(align="both"))


def metrics(p, plan, clear, profile):
    keys = [k for k, v in profile["rooms"].items() if v["kind"] == "consultation"]
    target = sum(p["rooms"][k]["area"] for k in keys)
    net = sum(clear[k] for k in keys)
    deep = 0
    aspect = []
    depths = Counter()
    for k, r in p["rooms"].items():
        b = plan["boxes"][k]
        dim = common(b, plan["boxes"][plan["access"][k]])[0]
        depths[round(b[dim + 2] - b[dim], 1)] += 1
        if k in keys:
            x, y = b[2] - b[0], b[3] - b[1]
            aspect.append(max(x, y) / min(x, y))
            deep += int(aspect[-1] > 2.00001)
    return dict(
        clinic=len(keys),
        net=round(net, 2),
        target=target,
        extra=round(100 * (net / target - 1), 2),
        elongated=deep,
        avg_ratio=round(mean(aspect), 2),
        depths=depths.most_common(),
        mape=round(mean(abs(clear[k] / r["area"] - 1) for k, r in p["rooms"].items()) * 100, 2),
        doors=Counter(d["kind"] for d in plan["doors"]),
    )


def experiment(folder):
    p = frozen("M")
    profile = conditions(p, [], "capacity")
    o = fixture(p)
    rows = []
    for depth in (6.4, 6.2):
        c = dict(
            depth=depth,
            branch=2.6,
            street=3.1,
            pitch=8,
            hub=6,
            spacing=1,
            balance="fit",
            deterministic_budget=1.2,
        )
        for name, project, org in scenarios(p, o, profile):
            row = dict(test=name, control=c, org=org)
            rows.append(row)
            try:
                plan = detail(project, org, c)
                result = measure(project, org, plan)
                row["errors"] = result["errors"]
                if not row["errors"]:
                    row.update(
                        plan=plan,
                        clear=result["clear"],
                        lengths=result["lengths"],
                        mean=round(mean(result["lengths"].values()), 2),
                        metrics=metrics(p, plan, result["clear"], profile),
                    )
            except Conflict as exc:
                row["errors"] = [str(exc)]
            print(
                depth,
                name,
                row.get("mean"),
                row.get("metrics", {}).get("extra"),
                row["errors"][:1],
                flush=True,
            )
    data = dict(project=fingerprint(p), solver=version("ortools"), seed=0, rows=rows)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "ablation.json").open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False)


def prototype(folder):
    """Additional two-unit study, excluded from the matched A-F comparison."""
    p = frozen("M")
    pairs = [("B07", "B08"), ("G02", "G03")]
    links = [dict(a=a, b=b, mode="return") for a, b in pairs]
    o = fixture(p) | interfaces(p, conditions(p, [], "capacity") | dict(align="both", centre=True), links, [])
    c = dict(
        depth=6.4, branch=2.6, street=3.1, pitch=8, hub=6, spacing=1, balance="fit", deterministic_budget=1.2
    )
    plan = detail(p, o, c)
    r = measure(p, o, plan)
    if r["errors"] or not all(plan["access"][a].startswith("$bay") for a, b in pairs):
        raise ValueError(r["errors"])
    with (folder / "prototype.json").open("x", encoding="utf8") as f:
        json.dump(
            dict(project=p, plan=plan, clear=r["clear"], intent=o, control=c, lengths=r["lengths"]),
            f,
            ensure_ascii=False,
        )


if __name__ == "__main__":
    (prototype if sys.argv[2:] == ["prototype"] else experiment)(DATA / sys.argv[1])
