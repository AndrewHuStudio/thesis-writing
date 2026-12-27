from diagnostic import *
from judge import inspect, assess
from finish import describe, read, plot, deepcopy, pymupdf
from statistics import mean


def metrics(record):
    plan = record["plan"]
    ratios = {}
    for k, pieces in plan["parts"].items():
        if k not in members:
            assert len(pieces) == 1
            r = pieces[0]
            dims = [r[j + 2] - r[j] for j in range(2)]
            ratios[k] = max(dims) / min(dims)
    a = record["facts"]["audit"]
    return dict(
        describe(record),
        aspect_max=max(ratios.values()),
        aspect_mean=mean(ratios.values()),
        elongated=sum(v > 2 for v in ratios.values()),
        spaces=len(plan["parts"]),
        area=plan["plate"][2] * plan["plate"][3] * design["metres_per_unit"] ** 2,
        overlap=a["overlap"],
        unassigned=a["unassigned"],
        posts_all=a["post_count"],
    )


def solve(mode, flag, budget):
    root = ROOT / (mode + str(flag))
    root.mkdir()
    data = read(ROOT / (mode + ".json"))
    begin = perf_counter()
    rows = []
    for base in data["arms"][flag]:
        start = perf_counter()
        plan = refine(b, base, budget, SEED)
        mid = perf_counter()
        rec = inspect(base, plan)
        row = {k: base[k] for k in ("draw", "changed", "recut")}
        row.update(
            status=plan["status"], spent=plan["spent"], cp=mid - start, check=perf_counter() - mid
        )
        if "facts" in rec:
            row["metrics"] = metrics(rec)
        write(root / (str(base["draw"]) + ".json"), dict(raw=plan, record=rec))
        rows.append(row)
        print(mode, flag, row["draw"], row["changed"], row["status"], "metrics" in row, flush=True)
    write(root / "summary.json", dict(rows=rows, seconds=perf_counter() - begin, budget=budget))


def report():
    old = read(OUT / "trial/locked.json")
    old["facts"] = assess(old["base"], old["plan"])
    print("previous", metrics(old))
    winners = []
    for mode in ("greedy", "dfs", "feedback"):
        arms = read(ROOT / (mode + ".json"))["arms"]
        pairs = [{v["draw"]: v for v in arm} for arm in arms]
        for flag in (0, 1):
            folder = ROOT / (mode + str(flag))
            info = read(folder / "summary.json")
            rows = info["rows"]
            good = [v for v in rows if "metrics" in v]
            print(
                folder.name,
                Counter(v["status"] for v in rows),
                len(good),
                sum(v["spent"] for v in rows),
                info["seconds"],
            )
            for v in good:
                i = v["draw"]
                other = pairs[1 - flag].get(i)
                diff = not other or other["zones"] != pairs[flag][i]["zones"]
                print(i, v["changed"], v["recut"], diff, v["metrics"])
                winners.append((v["metrics"]["cost"], mode, flag, i))
    if not winners:
        return
    cost, mode, flag, i = min(winners)
    rec = read(ROOT / (mode + str(flag)) / (str(i) + ".json"))["record"]
    base = next(v for v in read(ROOT / (mode + ".json"))["arms"][flag] if v["draw"] == i)
    assert assess(base, rec["plan"])["cost"] == cost
    display = deepcopy(b)
    for room in display["rooms"].values():
        if room.get("source") == "Analyst":
            room.pop("annotation", None)
    write(
        ROOT / "locked.json",
        dict(
            source=[mode, flag, i, rec["mode"]],
            brief=display,
            base=base,
            design=design,
            plan=rec["plan"],
            **rec["facts"]
        ),
    )
    write(
        ROOT / "lock-digest.json",
        dict(sha256=hashlib.sha256((ROOT / "locked.json").read_bytes()).hexdigest()),
    )
    plot(ROOT / "plan.pdf", ROOT)
    with pymupdf.open(ROOT / "plan.pdf") as doc:
        assert len(doc) == 1 and doc[0].get_text().count("诊室 ") >= 15
        doc[0].get_pixmap(matrix=pymupdf.Matrix(0.65, 0.65)).save(ROOT / "check.png")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        solve(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]))
    else:
        report()
