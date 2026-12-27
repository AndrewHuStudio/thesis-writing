"""Second comparison allocating the same aggregate CP budget over all complete starts."""

from pilot import *
from audit import audit
import traceback

for tag in (sys.argv[1:] or ["base", "testD", "span"]):
    folder = HERE / tag
    files = sorted(folder.glob("*[0-9].json"))
    spent = 0
    results = []
    budget = 6.3 / len(files)
    start = perf_counter()
    for f in files:
        d = json.loads(f.read_bytes())
        base = d["base"]
        plan = refine(b, base, budget, 17)
        spent += plan["spent"]
        result = dict(file=f.name, plan=plan)
        if "parts" in plan:
            try:
                result["audit"] = audit(base, plan)
            except AssertionError:
                result["failure"] = traceback.format_exc()
        results.append(result)
        print(
            tag,
            f.name,
            plan["status"],
            all(result.get("audit", {}).get("continuous", {"missing": False}).values()),
            flush=True,
        )
    with (folder / "equal.json").open("x", encoding="utf8") as out:
        json.dump(dict(spent=spent, seconds=perf_counter() - start, results=results), out)
