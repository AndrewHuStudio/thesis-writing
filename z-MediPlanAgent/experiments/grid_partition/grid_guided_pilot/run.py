from pilot import *
import sys

seed, draws, tries, budget = 17, 16000, 14, 0.7
guided = None if sys.argv[1] == "original" else bool(int(sys.argv[1]))
pitch = float(sys.argv[2])
out = HERE / sys.argv[3]
out.mkdir()
start = perf_counter()
bases, fail = sample(seed, draws, tries, guided, pitch)


def save(name, d):
    with (out / name).open("x", encoding="utf8") as f:
        json.dump(d, f, ensure_ascii=False)


save(
    "input.json",
    dict(
        seed=seed,
        draws=draws,
        tries=tries,
        budget=budget,
        guided=guided,
        pitch=pitch,
        fail=fail,
        digest=digest,
        missing=missing,
    ),
)
for i, base in enumerate(bases):
    plan = refine(b, base, budget, seed)
    report = evaluate(b, [(base, plan)])[0]
    print(i, base["draw"], plan["status"], report.get("reason"), flush=True)
    save(str(i) + ".json", dict(base=base, plan=plan, report=report))
save("time.json", perf_counter() - start)
