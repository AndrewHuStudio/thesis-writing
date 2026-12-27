"""Apply identical portal positioning and selection to both conditions."""

from paired import OUT, write, perf_counter, b, design, json, sys, math, hashlib
from paths import journeys, reserve, unit, net_spaces, box, walks
from dimensions import approach_doors
from audit import audit
from deliver import verify
from copy import deepcopy
import traceback


def assess(base, plan):
    facts = audit(base, plan)
    assert all(facts["continuous"].values()), "turn continuity"
    assert min(map(min, facts["metrics"]["widths"].values())) >= design["clear_goal"], "clear width"
    facts["terminal_paths"] = verify(plan)
    route = journeys(plan)
    facts["journeys"] = route
    free = reserve(plan, [(a, z) for a, z, _, _ in facts["walls"]])
    facts["reserve"] = free
    # All terms in metres. Missing requested frontage costs one characteristic
    # floor length per pair, not a fictitious minimum width or a required hole.
    length = math.sqrt(plan["plate"][2] * plan["plate"][3]) * unit
    bay = facts["metrics"]["max_bay"]
    unsupported = len(facts["free_posts"]) / facts["audit"]["post_count"]
    cost = sum(route[k] for k in ("mean", "worst", "branch", "patient_mean", "patient_max"))
    cost += bay + unsupported * length + length * sum(x <= 0 for x in free)
    facts["cost"] = cost
    return facts


def move_entry(plan):
    """Reuse the approved exterior exposure, mode, clear span and face normal."""
    plan = deepcopy(plan)
    main = next(d for d in plan["doors"] if d["mode"] == "main")
    k = main["a"]
    axis = main["axis"]
    t = 1 - axis
    net = net_spaces(plan, design)[k]
    links = [d for d in plan["doors"] if d["mode"] == "public" and k in (d["a"], d["b"])]
    if not links:
        return plan
    positions = [deepcopy(main)]
    wall = main["point"][axis]
    for i, r in enumerate(plan["parts"][k]):
        if wall not in (r[axis], r[axis + 2]):
            continue
        for a, z in zip(plan["grid"][t], plan["grid"][t][1:]):
            lo = max(a + design["post"] / 2 / unit, r[t] + design["wall"] / 2 / unit)
            hi = min(z - design["post"] / 2 / unit, r[t + 2] - design["wall"] / 2 / unit)
            if hi - lo < main["width"]:
                continue
            for pos in (lo + main["width"] / 2, (lo + hi) / 2, hi - main["width"] / 2):
                tick = round(pos, 1)
                if min(tick - lo, hi - tick) < main["width"] / 2 - 1e-6:
                    continue
                d = deepcopy(main)
                d["point"][t] = tick
                d["pair"] = [[k, i], None]
                if d not in positions:
                    positions.append(d)
    lengths = [walks(net, [link] + positions, design) for link in links]
    loads = [len(b["graph"].get(d["b"] if d["a"] == k else d["a"], [])) + 1 for d in links]

    def penalty(i):
        return sum(w * row[i] for w, row in zip(loads, lengths)) / sum(loads) + max(
            row[i] for row in lengths
        )

    main.update(positions[min(range(len(positions)), key=penalty)])
    return plan


def inspect(base, plan):
    record = dict(status=plan["status"], options=[])
    if "parts" not in plan:
        return record
    # A failed variant cannot earn credit. Retain failures and the actual winner.
    options = []
    for mode in ("raw", "interior", "entry", "both"):
        try:
            trial = move_entry(plan) if mode in ("entry", "both") else plan
            if mode in ("interior", "both"):
                trial = approach_doors(b, trial, design)
            facts = assess(base, trial)
            options.append((facts["cost"], mode, trial, facts))
            record["options"].append(dict(mode=mode, cost=facts["cost"], routes=facts["journeys"]))
        except (AssertionError, ValueError) as error:
            record["options"].append(dict(mode=mode, failure=traceback.format_exc()))
    if options:
        _, mode, plan, facts = min(options, key=lambda x: x[0])
        record.update(mode=mode, plan=plan, facts=facts)
    return record


if __name__ == "__main__":
    root = OUT / sys.argv[1]
    block = root / sys.argv[2]
    summary = []
    start = perf_counter()
    data = json.loads((block / "starts.json").read_bytes())
    for base in data["bases"]:
        i = base["draw"]
        plan = json.loads((block / f"{i}.json").read_bytes())["plan"]
        rec = inspect(base, plan)
        write(block / f"check-{i}.json", rec)
        if "facts" in rec:
            f = rec["facts"]
            values = [
                round(f["journeys"][k], 2)
                for k in ("mean", "worst", "branch", "patient_mean", "patient_max")
            ]
            print(i, rec["mode"], values, f["reserve"], round(f["cost"], 2), flush=True)
            summary.append((f["cost"], i))
        else:
            print(i, rec["status"], "rejected", flush=True)
    write(block / "review.json", dict(seconds=perf_counter() - start, ranking=sorted(summary)))
