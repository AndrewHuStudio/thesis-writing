"""A/B share a sample. C receives equal outer trial count, not equal CPU time."""

from time import monotonic
from copy import deepcopy
from unittest.mock import patch
import json
from layout_engine.study import study
from layout_engine.use import inspect
from layout_engine import openings, assembly
from layout_engine.structure import network
from .sites import ROOT, frozen
from .probe import concept, CONTROL


def preference(row):
    u = row["usage"]
    j = u["journeys"]
    return (
        j["from_wait"]["max"] > 15,
        j["patient"]["mean"],
        j["staff"]["mean"],
        u["shared_waste_supply"],
        u["narrow_recess_m2"],
    )


def evaluate(p, o, control):
    t = monotonic()
    with (
        patch.object(openings, "detail", wraps=openings.detail) as detailed,
        patch.object(assembly, "materialize", wraps=assembly.materialize) as coarse,
    ):
        row = study(p, o, [control])[0]
    row.update(seconds=round(monotonic() - t, 3), coarse=coarse.call_count, details=detailed.call_count)
    if not row["errors"]:
        if "usage" not in row:
            row["usage"], _ = inspect(p, o, row["plan"])
            row["errors"].extend(row["usage"]["errors"])
        row["network"] = sorted(network(row["plan"]).edges)
    row["reviewed_seconds"] = round(monotonic() - t, 3)
    row["intent"] = o
    return row


def run(size):
    p = frozen(size)
    common = concept(p, True)
    base = {
        k: common[k]
        for k in ("main", "staff", "waste", "first", "groups", "entries", "secondary", "direct", "near")
    }
    rest = [g["name"] for g in base["groups"] if g["name"] != base["first"]]
    records = {"AB": [], "C": []}
    for index in range(3):
        legacy = dict(
            order=[base["first"]] + rest[index:] + rest[:index],
            breadth=[26, 44, 65][index],
            depth=[4.5, 5, 5.5][index],
            link=3 + index * 0.3,
            pitch=7.5,
            weight=2,
        )
        records["AB"].append(evaluate(p, base, legacy))
        o = deepcopy(common)
        if index == 1:
            o["attach"]["W1"] = "FOY"
        if index == 2:
            o["centres"].append(dict(id="JCT", use="hall", area=16, title="分诊厅"))
            o["links"].append(["STREET", "JCT"])
            o["attach"]["W1"] = "JCT"
            o["attach"]["tech"] = "JCT"
        control = CONTROL | dict(depth=legacy["depth"], seed=42 + index, clearance=legacy["link"])
        records["C"].append(evaluate(p, o, control))
    choices = {}
    for name, rows in records.items():
        valid = [i for i, r in enumerate(rows) if not r["errors"]]
        if name == "AB":
            choices["A"] = valid[0] if valid else None
        choices[name[-1]] = min(valid, key=lambda i: preference(rows[i])) if valid else None
    return dict(records=records, choices=choices)


if __name__ == "__main__":
    for size in "SML":
        path = ROOT / (size + "-joint.json")
        if path.exists():
            raise FileExistsError(path)
        result = run(size)
        path.write_text(json.dumps(result, ensure_ascii=False), "utf8")
        print(
            size,
            result["choices"],
            [(r["errors"][:1], r["reviewed_seconds"]) for rows in result["records"].values() for r in rows],
            flush=True,
        )
