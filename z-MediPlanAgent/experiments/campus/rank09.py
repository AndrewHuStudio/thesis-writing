"""Paired, offline CP-SAT rank ablation on the two graphs reaching detailed coordination.
Same inventory, model, budget, task and role decisions. No further model requests."""

from unittest.mock import patch
from hashlib import sha256
import os, sys
from agents.layer_design import variants
from layout_engine import layer_search
from layout_engine.joint_search import operations
from layout_engine.validation import fingerprint
from tools.campus_patterns import preferences
from tools.group_brief import BRIEF, ORG, STUDY, PROJECT
from .campaign09 import BATCH, write, log, load, offline, local_env, setup
from .coop_audit import history


def compare(folder, variant_index=-1):
    snapshot = history(folder)
    ledger = load(folder / "ledger.json")
    db = folder / "project.sqlite3"
    assert sha256(db.read_bytes()).hexdigest() == ledger["database"]
    s = snapshot[STUDY, ledger["versions"][STUDY]]
    assert s["sources"][ORG] == ledger["versions"][ORG]
    b = snapshot[BRIEF, s["sources"][BRIEF]]
    i = snapshot[ORG, s["sources"][ORG]]["intent"]
    p = b["problem"]
    ctl = s["trials"][0]["control"] | dict(brief09=True, estimate_groups=True, rounds=1)
    d = next(x for x, y in variants(i, b) if x and x["variant"] == s["search"][variant_index]["variant"])
    from layout_engine.brief_grid import prepare

    prepare(d)
    original = s["search"][variant_index]["solver"]
    assert d["graph"] == original["compiled"] and d["preference"] == original["prefer"]
    # Compute the reservation and local candidates once, then share both immutable inputs.
    reserve = layer_search.reserve(d["effective"], d["graph"], d["sizes"], d["concept"], ctl)
    coarse, units = reserve
    pool = layer_search.local_options(d["graph"], d["sizes"], units, coarse["state"], ctl)

    def signature():
        return fingerprint(
            {u: [[v["ports"], v["result"].get("plan")] for v in a] for u, a in pool[0].items()}
        )

    digest = signature()
    output = dict(
        variant=d["variant"],
        study=ledger["versions"][STUDY],
        inventory=digest,
        control=ctl,
        graph=fingerprint(d["graph"]),
        source=ledger["database"],
    )
    boxes = []
    with (
        patch.object(layer_search, "reserve", return_value=reserve),
        patch.object(layer_search, "local_options", return_value=pool),
    ):
        for label, enabled in [("ranked", True), ("neutral", False)]:
            soft = i["ranked"] if enabled else [x | dict(frontage_weight=120) for x in i["ranked"]]
            assert {r["id"] for r in soft} == {r["id"] for r in i["ranked"]}
            row = layer_search.solve(p, d | dict(preference=soft), ctl)
            assert digest == signature()
            event = row["search"]["events"][0]
            q = event["position"]
            boxes.append(q.get("boxes"))
            obs = dict(
                status=q["status"],
                seed=q["seed"],
                budget=q["budget"],
                workers=q["workers"],
                rank=[[r["id"], r["frontage_weight"]] for r in soft],
                options=event["options"],
                errors=row["errors"],
                seconds=q["seconds"],
                placement=fingerprint(q["boxes"]) if "boxes" in q else None,
                reproduced=bool(q.get("boxes"))
                and q["boxes"] == original["events"][0]["position"].get("boxes"),
            )
            if not row["errors"]:
                op = operations(p, d, row["plan"], row["check"])
                obs.update(issues=op["issues"], entry=op["entry"], plan_id=row["check"]["plan_id"])
            output[label] = obs
    for key in ("options", "seed", "workers", "budget"):
        assert output["ranked"][key] == output["neutral"][key]
    if all(boxes):
        output["changed"] = [k for k in p["rooms"] if boxes[0][k] != boxes[1][k]]
    assert sha256(db.read_bytes()).hexdigest() == ledger["database"]
    return output


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    os.environ["MEDIPLAN_ROOM_TARGETS"] = "programme-area/1"
    for label in [arg for arg in sys.argv[1:] if arg != "--first"]:
        f = BATCH / label
        out = f / "ranking.json"
        if out.exists():
            raise FileExistsError(out)
        data = compare(f, 0 if "--first" in sys.argv else -1)
        write(out, data)
        log(label + " 同图、同批候选、同预算，首轮精排离线比较分数加权与等权，未重调智能体。")
        print(
            label,
            [(k, data[k]["status"], data[k]["errors"], data[k]["reproduced"]) for k in ("ranked", "neutral")],
            len(data.get("changed", [])),
            flush=True,
        )
