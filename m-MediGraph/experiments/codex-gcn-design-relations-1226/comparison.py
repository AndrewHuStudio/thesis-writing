"""Exploratory context only. Prior runs did not use the same feature/selection protocol."""
from design_graph import np, read, sha, PREV, SEEDS
from evidence import put
from measurement import SIZES, RATES, paired, summary


def compare(out, check=False):
    old = PREV / "run02"
    receipt = read(old/"checkpoint-evaluation.json")
    assert sha(old/"results.json") == receipt["metrics"]
    assert sha(old/"by_plan.json") == receipt["by_plan"]
    earlier = read(old/"by_plan.json")
    prior = read(old/"results.json")
    rows = read(out/"baseline-by-plan.json")["rows"]["GroupDemand"]
    refs = {(r["sid"], r["fold"], r["source"], r["n"], r["pos"], r["endpoints"],
             tuple(r[str(k)]["budget"] for k in RATES)) for r in rows}
    assert len(refs) == len(rows) == 110
    diffs = {}
    for arm in ("Frequency", "SoftMLP", "OrgMLP", "OrgGCN", "Off"):
        other = earlier[arm]
        assert len(other) == 330
        for seed in SEEDS:
            matching = {(r["sid"], r["fold"], r["source"], r["n"], r["pos"], r["positive_endpoints"],
                         tuple(r[str(k)]["budget"] for k in RATES)) for r in other if r["seed"] == seed}
            assert matching == refs
        for r in other:
            r["endpoints"] = r["positive_endpoints"]
            for k in RATES:
                v = r[str(k)]
                v["correct_nodes"] = v["hit_nodes"]
        observed = summary(other)
        for scope, _ in SIZES:
            for k in RATES:
                actual = observed[scope]["mean"][str(k)]
                old_row = prior["models"][arm][scope]["mean"][str(k)]
                for col, x in actual.items():
                    assert abs(x - old_row["hit_coverage" if col == "correct_coverage" else col]) < 1e-9
        diffs[arm] = {scope: {str(k): paired(rows, other, k, scope == "large") for k in RATES}
                      for scope, _ in SIZES}
    result = dict(comparison="GroupDemand minus previous archive. Inputs and checkpoint criteria differ.",
                  reference=receipt, compared_by_source=diffs)
    put(out/"historical-comparison.json", result, check)
    return result
