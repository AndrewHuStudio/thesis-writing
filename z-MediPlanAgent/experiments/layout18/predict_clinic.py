"""Check local matching independently of plan selection and full geometric certification."""

import json
import sys
from copy import deepcopy
from hashlib import sha256
from itertools import product

from core.workspace import ROOT
from experiments.layout18.predict import commissions
from tools.layout17.topology import intent, program
from tools.layout18.clinic import arrange_unit
from tools.layout18.knowledge import apply_priors
from tools.layout18.relations import CACHE, MODELS, predict_local
from tools.layout18.units import assemble


def check(rows, c):
    ledger = {r["key"]: r for r in c["schedule"]}
    boxes = {r["id"]: r["box"] for r in rows}
    issues = []
    for r in rows:
        if not r.get("via"):
            continue
        x, y, u, v = r["box"]
        key = r["id"]
        i, j, k, m = boxes[r["via"]]
        a, b = min(u, k) - max(i, x), min(v, m) - max(j, y)
        if abs(min(a, b)) > 1e-5 or max(a, b) < 1.54:
            issues.append(
                {"issue": "via", "id": key, "via": r["via"], "box": r["box"], "host": boxes[r["via"]]}
            )
        item = ledger[r["key"]]
        w, h = u - x - 0.16, v - y - 0.16
        if (
            min(w, h) < item["mindim"] - 1e-6
            or not item["min_area"] - 1e-6 <= w * h <= item["max_area"] + 1e-6
        ):
            issues.append({"issue": "envelope", "id": key, "box": r["box"]})
    return issues


def main(label):
    dest = CACHE.parent / f"clinic-{label}.json"
    if dest.exists():
        raise FileExistsError(dest)
    records = []
    for name, request in commissions().items():
        if name not in (
            "Base",
            "Medium",
            "Campus",
            "Regional",
            "Marked",
            "SlenderAuto",
            "Large",
            "ElbowAuto",
        ):
            continue
        c = apply_priors(program(request))
        g = intent(c)
        try:
            parts, _ = assemble(c, g, 8.4)
        except ValueError as e:
            records.append({"case": name, "assembly_failure": str(e)})
            continue
        for group in c["departments"]:
            for model, split in product(("None", *MODELS), (False, True)):
                unit = deepcopy(parts[group])
                pairs = [] if model == "None" else predict_local(c, group, model)["pairs"]
                result = arrange_unit(unit, c, c["precedents"][group], pairs, interior=split)
                issues = check(unit.rows, c)
                record = {
                    "case": name,
                    "group": group,
                    "model": model,
                    "interior": split,
                    "split": result["split"],
                    "changes": result["changes"],
                    "hall": result["on_hall"],
                    "issues": issues,
                }
                records.append(record)
    hashes = {
        k: sha256((ROOT / "tools/layout18" / k).read_bytes()).hexdigest()
        for k in ("clinic.py", "knowledge.py", "units.py", "relations.py")
    }
    with dest.open("x", encoding="utf8") as file:
        json.dump(
            {
                "checks": "room dimensions at 0.16 m wall deduction, 1.54 m shared frontage, 8.4 m grid",
                "sha256": hashes,
                "results": records,
            },
            file,
            ensure_ascii=False,
        )
    failed = [r for r in records if r.get("issues") or r.get("assembly_failure")]
    print(
        "Trials",
        len(records),
        "issues",
        len(failed),
        "actual splits",
        sum(bool(r.get("split")) for r in records),
    )
    print(failed[:1])


if __name__ == "__main__":
    main(sys.argv[1])
