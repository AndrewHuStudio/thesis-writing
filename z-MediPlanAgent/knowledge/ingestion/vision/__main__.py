"""Select and enrich visual knowledge from a completed MediPlan inventory."""

import argparse
import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from filelock import FileLock

from ...evaluation.vlm_benchmark.run import APP, WORK, connection, digest, write_json
from .catalog import candidates
from .pipeline import MAIN_MODEL, REVIEW_MODEL, VisionRun, read_json, timestamp


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed", type=Path, default=APP / "knowledge/processed")
    parser.add_argument("--policies", type=Path, default=Path(__file__).with_name("policies.json"))
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--item", action="append", default=[], help="candidate ID from --list")
    parser.add_argument("--pilot", action="store_true", help="restrict to the pinned representative samples")
    parser.add_argument("--list", action="store_true", help="list selected candidates without API calls")
    parser.add_argument("--screen-only", action="store_true")
    parser.add_argument("--limit", type=int, help="maximum new extraction requests before retries")
    parser.add_argument("--review", action="store_true", help="allow explicit Carbon cross-checks")
    parser.add_argument("--review-limit", type=int, default=1)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--screen-batch", type=int, choices=range(1, 19), default=8)
    parser.add_argument("--retries", type=int, choices=range(4), default=1)
    parser.add_argument("--model", default=os.environ.get("MEDIPLAN_VISION_MODEL", MAIN_MODEL))
    parser.add_argument("--review-model", default=os.environ.get("MEDIPLAN_VISION_REVIEW_MODEL", REVIEW_MODEL))
    args = parser.parse_args()
    if (args.limit is not None and args.limit < 0) or args.review_limit < 0:
        parser.error("limits must be nonnegative")
    return args


def selection(processed, policy, args):
    names = {Path(name).as_posix() for name in args.file}
    pilot = policy["pilot"] if args.pilot else {}
    if pilot:
        names = names & pilot.keys() if names else set(pilot)
        if not names:
            raise ValueError("No pilot document matches --file")
    rows = list(candidates(processed, policy["profiles"], names))
    if pilot:
        rows = [candidate for candidate in rows
                if any(item["id"] in pilot[candidate.source["path"]] for item in candidate.evidence)]
        missing = {(name, ev) for name in names for ev in pilot[name]} - {
            (c.source["path"], item["id"]) for c in rows for item in c.evidence
        }
        if missing:
            raise ValueError(f"Pilot evidence missing: {sorted(missing)}")
    if args.item:
        unknown = set(args.item) - {candidate.id for candidate in rows}
        if unknown:
            raise ValueError(f"Unknown candidate IDs: {sorted(unknown)}")
        rows = [candidate for candidate in rows if candidate.id in args.item]
    return rows


def usage(attempts):
    pricing = read_json(WORK / "pricing.json", {})
    ratio = pricing.get("default_group_ratio", 1)
    rates = {row["model_name"]: row for row in pricing.get("models", [])}
    totals = defaultdict(lambda: {"input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
                                  "usage_receipts": 0, "attempts": 0, "costed_attempts": 0,
                                  "estimated_usd": 0.0})
    for event in attempts:
        total = totals[event["model"]]
        total["attempts"] += 1
        values = event.get("usage") or {}
        incoming = values.get("prompt_tokens", values.get("input_tokens"))
        outgoing = values.get("completion_tokens", values.get("output_tokens"))
        if not isinstance(incoming, int) or not isinstance(outgoing, int):
            continue
        details = values.get("prompt_tokens_details") or values.get("input_tokens_details") or {}
        cached = details.get("cached_tokens") or 0
        total["input_tokens"] += incoming
        total["output_tokens"] += outgoing
        total["cached_tokens"] += cached
        total["usage_receipts"] += 1
        if rate := rates.get(event["model"]):
            base = 2 * rate["model_ratio"] * ratio
            total["estimated_usd"] += base * (incoming - cached + cached * rate["cache_ratio"]
                                               + outgoing * rate["completion_ratio"]) / 1_000_000
            total["costed_attempts"] += 1
    for total in totals.values():
        if not total["costed_attempts"]:
            total["estimated_usd"] = None
    return {"pricing_source": pricing.get("url"), "pricing_fetched_utc": pricing.get("fetched_utc"),
            "per_model": dict(totals)}


def summarize(vision, selected, screened, enhanced, reviews, wall):
    documents = defaultdict(lambda: defaultdict(Counter))
    combined = []
    for candidate in selected:
        screen, result = screened[candidate.id], enhanced.get(candidate.id, {})
        status = result.get("status") or {"skip": "skipped", "enhance": "pending_enhancement",
                                          "review": "needs_review", "failed": "failed"}[screen["action"]]
        grade = screen["grade"] or "unclassified"
        counts = documents[candidate.source["path"]][candidate.kind]
        counts[f"grade_{grade}"] += 1
        counts[status] += 1
        combined.append({
            "id": candidate.id, "document": candidate.source["path"], "kind": candidate.kind, "status": status,
            "grade": screen["grade"], "evidence_ids": [e["id"] for e in candidate.evidence],
            "screen": vision.checkpoint(candidate, "screen", screen["signature"]).relative_to(vision.out).as_posix(),
            "enhancement": (vision.checkpoint(candidate, "enhance", result["signature"])
                            .relative_to(vision.out).as_posix() if result else None),
            "review": (vision.checkpoint(candidate, "review", reviews[candidate.id]["signature"])
                       .relative_to(vision.out).as_posix() if candidate.id in reviews else None),
        })
    attempts = sorted(vision.attempts, key=lambda entry: (entry["started_utc"], entry["request"]))
    return {
        "run_id": vision.run_id, "started": vision.started, "ended": timestamp(), "wall_seconds": round(wall, 3),
        "models": {"main": vision.model, "review": vision.review_model},
        "prompt_sha256": {name: digest(text) for name, text in vision.prompts.items()},
        "documents": documents, "items": combined, "attempts": attempts, "usage": usage(attempts),
        "grades": Counter(item["grade"] or "unclassified" for item in combined),
        "statuses": Counter(item["status"] for item in combined),
        "review_statuses": Counter(item["status"] for item in reviews.values()),
    }


def run(args):
    start = time.perf_counter()
    processed = args.processed.resolve(strict=True)
    policy = read_json(args.policies, {})
    selected = selection(processed, policy, args)
    if args.list:
        for item in selected:
            print(json.dumps({"id": item.id, "kind": item.kind, "document": item.source["path"],
                              "captions": item.evidence[0]["captions"]}, ensure_ascii=False))
        return 0
    base, key = connection()
    out = processed / "vision"
    if out.resolve() != out:
        raise ValueError("Vision output path is redirected")
    out.mkdir(exist_ok=True)
    with FileLock(str(out / ".lock"), timeout=0):
        vision = VisionRun(processed, out, base, key, args.model, args.review_model,
                           args.workers, args.retries, args.screen_batch)
        screened = vision.screen(selected)
        print(json.dumps({"screened": len(screened),
                          "actions": Counter(item["action"] for item in screened.values())},
                         ensure_ascii=False), flush=True)
        eligible = [candidate for candidate in selected if screened[candidate.id]["action"] == "enhance"]
        eligible.sort(key=lambda candidate: (screened[candidate.id]["grade"] != "A", candidate.id))
        enhanced = {candidate.id: previous for candidate in eligible
                    if (previous := vision.cached_enhancement(candidate, screened[candidate.id]))}
        pending = [candidate for candidate in eligible if candidate.id not in enhanced]
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            if not args.screen_only:
                for result in executor.map(lambda c: vision.enhance(c, screened[c.id]), pending[:args.limit]):
                    enhanced[result["id"]] = result
                    print(f"{result['id']} {result['status']}", flush=True)
        reviewable = [candidate for candidate in selected if screened[candidate.id]["action"] == "review"
                      or candidate.id in enhanced]
        review_inputs = {c.id: {**screened[c.id], "primary_status": enhanced.get(c.id, {}).get("status")}
                         for c in reviewable}
        reviews = {c.id: old for c in reviewable
                   if (old := vision.cached_enhancement(c, review_inputs[c.id], review=True))}
        if args.review and not args.screen_only:
            requested = [c for c in reviewable if c.id not in reviews and (
                c.id in args.item or screened[c.id]["action"] == "review"
                or enhanced[c.id]["status"] == "needs_review"
            )]
            for candidate in requested[:args.review_limit]:
                reviews[candidate.id] = vision.enhance(candidate, review_inputs[candidate.id], review=True)
        summary = summarize(vision, selected, screened, enhanced, reviews, time.perf_counter() - start)
        manifest = out / "runs" / f"{vision.run_id}.json"
        write_json(manifest, summary)
        print(json.dumps({"manifest": str(manifest), "grades": summary["grades"],
                          "statuses": summary["statuses"], "usage": summary["usage"]}, ensure_ascii=False), flush=True)
    return int(bool(summary["statuses"].get("failed")))


if __name__ == "__main__":
    raise SystemExit(run(arguments()))
