"""Paired stage counts, exact coverage on raw starts and accepted plans."""

from verify import *
from shapely import box, union_all


def evidence():
    record = {}
    for mode in ("greedy", "dfs", "feedback"):
        data = read(ROOT / (mode + ".json"))
        comparison = []
        ids = []
        for flag in (0, 1):
            folder = ROOT / (mode + str(flag))
            summary = read(folder / "summary.json")
            rows = summary["rows"]
            bases = data["arms"][flag]
            assert len(bases) == len(rows)
            assert len(rows) * summary["budget"] <= TOTAL + 1e-7
            valid = {}
            for base, row in zip(bases, rows):
                i = base["draw"]
                assert row["draw"] == i
                parts = base["parts"]
                assert set(parts) == set(aim)
                cells = [box(*r) for group in parts.values() for r in group]
                plate = box(*base["plate"])
                assert union_all(cells).equals(plate)
                assert abs(sum(c.area for c in cells) - plate.area) < 1e-6
                assert all(p.shared(parts[a], parts[z]) > 0 for a, z, m in linked(b))
                assert all(
                    max(p.rim(r, base["plate"], g) for r in parts[k]) > 0
                    for k, g in b["entrance"].items()
                )
                assert base["stats"]["expanded"] <= 2 * TRIES * len(members)
                if "metrics" in row:
                    valid[i] = row["metrics"]
            ids.append(set(valid))
            changed = [v for v in rows if v["changed"]]
            comparison.append(
                dict(
                    stages=data["counts"][flag],
                    search=data["stats"][flag],
                    cp=Counter(v["status"] for v in rows),
                    valid=len(valid),
                    cp_seconds=sum(v["cp"] for v in rows),
                    audit_seconds=sum(v["check"] for v in rows),
                    spent=sum(v["spent"] for v in rows),
                    changed=changed,
                    recut_valid=[v["draw"] for v in rows if v["recut"] and v["draw"] in valid],
                    best=min(valid, key=lambda i: valid[i]["cost"], default=None),
                    averages=(
                        {
                            k: mean(m[k] for m in valid.values())
                            for k in (
                                "mean",
                                "worst",
                                "branch",
                                "span",
                                "posts",
                                "width",
                                "aspect_max",
                                "elongated",
                            )
                        }
                        if valid
                        else {}
                    ),
                )
            )
        record[mode] = dict(
            paired_search_seconds=data["seconds"],
            arms=comparison,
            both=sorted(ids[0] & ids[1]),
            area_only=sorted(ids[0] - ids[1]),
            axis_only=sorted(ids[1] - ids[0]),
        )
    write(ROOT / "evidence.json", record)
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    evidence()
