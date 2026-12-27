"""Re-measure the five archived central-hall variants. No candidate generation or seeding."""
import argparse
from hashlib import sha256
import json

from cases import HERE, replay
from measure import summarize
from routes import audit

BASE = HERE.parent / "local-prior-v11"
HISTORY = replay.ACCEPTANCE / "codex-cleanup-1226"


def main(label):
    if not label.isascii() or not label.replace("-", "").isalnum():
        raise ValueError("Use a new alphanumeric label.")
    prefix = HERE / ("v11-" + label)
    report, log = prefix.with_suffix(".json"), prefix.with_suffix(".log")
    if report.exists() or log.exists():
        raise FileExistsError("Use a fresh label to preserve existing evidence.")
    fingerprints = {}

    def load(path):
        raw = path.read_bytes()
        fingerprints[path.relative_to(HERE.parents[1]).as_posix()] = sha256(raw).hexdigest()
        return json.loads(raw)

    frozen, args = replay.source(46)
    problem = frozen["design_brief"][1]["problem"]
    contract = load(BASE / "phase1_seed43/contract.json")
    generation = load(BASE / "continue_phase1_50_adaptive_recess_cut_corrected.json")
    archive = load(BASE / "zero_final_audit.json")
    representative = load(BASE / "representative.json")
    previous = load(HISTORY / "final-v11-readback.json")
    reference = load(HISTORY / "routes.json")["cases"]
    compiled = contract["compiled"]
    assert len(previous) == len(archive) == 5
    assert archive[0]["plan"] == representative["plan"]
    assert contract["seed"] == 43 and generation["protocol"]["seed"] == 50
    assert len({replay.digest(r["plan"]["boxes"]) for r in archive}) == 5

    checks, measurements = [], []
    for idx, item in enumerate(archive):
        plan = item["plan"]
        assert plan["boxes"] == generation["candidates"][item["index"]]["boxes"]
        current = json.loads(json.dumps(summarize(problem, compiled, plan)))
        route = json.loads(json.dumps(audit(problem, compiled, plan)))
        required = len(route["trips"])
        complete = sum(t["connected"] for t in route["trips"])
        check = dict(index=idx, historical_candidate=item["index"], plan_id=current["plan_id"],
                     measurement_equal=current == previous[idx], route_equal=route == reference[f"v11_{idx}"],
                     required_trips=required, connected_trips=complete, staff=route["counts"],
                     role_totals=route["roles"], route_sha256=replay.digest(route))
        checks.append(check)
        measurements.append(current)
    result = dict(scope="Historical v11 geometry under its own graph and area policy. No new floor.",
                  input_sha256=fingerprints, source_sha256=replay.digest([frozen, args]),
                  structural_seed=contract["seed"], continuation_seed=generation["protocol"]["seed"],
                  checks=checks, measurements=measurements)
    with report.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    with log.open("x", encoding="utf8") as stream:
        for check, row in zip(checks, measurements):
            msg = ("v11 #{index} geometry_equal={measurement_equal} routes_equal={route_equal} "
                   "trips={connected_trips}/{required_trips} rooms={rooms_present} "
                   "openings={verified_cuts}/{openings} shell={shell_m2} unassigned={unassigned_m2} "
                   "min_strip={min_strip_m} errors={review_errors}").format_map(check | row)
            print(msg, flush=True)
            print(msg, file=stream)
    for check, row in zip(checks, measurements):
        assert check["measurement_equal"] and check["route_equal"], check["index"]
        assert check["connected_trips"] == check["required_trips"] == 11
        assert row["rooms_present"] == 46 and not row["missing_rooms"] and not row["review_errors"]
        assert row["verified_cuts"] == row["openings"] == 67 and not row["missing_required_cuts"]
        assert row["unassigned_m2"] == 0 and row["min_strip_m"] == 2.4
        assert not row["area_violations"] and not row["below_short_after_posts"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("label", help="new label for the readback JSON and log")
    main(parser.parse_args().label)
