"""Recompute the same roles with an additional 450 mm column setback."""

from concurrent.futures import ProcessPoolExecutor

from tools.layout14.paths import clearance_paths

from .batch import BASE, read, write


def one(folder):
    plan = read(folder / "r01.json")
    before = read(folder / "review01.json")
    result = clearance_paths(plan, before)
    result["digest"] = plan["digest"]
    result["before"] = read(folder / "check.json")["metrics"]["column_near_routes"]
    write(BASE / "paths" / (folder.name + ".json"), result)
    return (
        folder.name,
        result["ok"],
        result["before"],
        result.get("check"),
        len(result.get("indoor_near", [])),
        result["issues"][:2],
    )


def main():
    (BASE / "paths").mkdir(exist_ok=True)
    items = []
    for batch in ("study", "variety"):
        root = BASE / "runs" / batch
        items.extend(
            root / r["label"] for r in read(root / "summary.json") if r["ok"] and "-free-" not in r["label"]
        )
    with ProcessPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(one, items))
    write(BASE / "paths/summary.json", rows)
    print("artifacts", len(rows), "hard issues", [r for r in rows if not r[1]])
    print(
        "near",
        sum(r[2] for r in rows if r[1]),
        sum(r[3]["column_near_routes"] for r in rows if r[1]),
        "indoors",
        sum(r[4] for r in rows),
    )


if __name__ == "__main__":
    main()
