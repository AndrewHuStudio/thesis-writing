"""Replay archived publishing failures and progress controls without running agents."""

import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path

from core.repeated_calls import HISTORY_MESSAGES, failure_feedback
from experiments.backend_execution_audit import checkpoint_index, signature


PUBLISH = "publish_design_brief"
ERROR = "invalid_issue_response"
FAILURE_CASES = {
    "ambiguous/02-user-reply": (42, 4, 3),
    "change/01-initial": (6, None, 4),
    "conflict/02-user-reply": (82, 75, 3),
    "county/01-initial": (4, None, 3),
    "explicit/01-initial": (42, 13, 3),
}
PROGRESS_CASES = {
    "county-evidence-recovered/03-recover-evidence": {"read_knowledge_evidence", "report_design_issue"},
    "change/02-after-fix": {"compare_design_brief", "publish_spatial_topology"},
    "explicit-retest/01-initial": {PUBLISH, "publish_spatial_topology"},
}


def replay(source):
    totals = Counter()
    stages = {}
    for scenario in sorted(source.glob("*/scenario.json")):
        calls, database = checkpoint_index(scenario.parent)
        totals.update(databases=1, checkpoints=database["checkpoints"])
        for journal in sorted(scenario.parent.glob("*/events.jsonl")):
            stage = f"{scenario.parent.name}/{journal.parent.name}"
            result = replay_stage(journal, calls)
            stages[stage] = result
            for key in ("receipts", "matched", "publications", "failures", "tokens", "adjacent"):
                totals[key] += result[key]
    totals["stages"] = len(stages)
    return {"totals": dict(totals), "stages": stages}


def replay_stage(journal, calls):
    previous, model = {}, {}
    history = defaultdict(lambda: deque(maxlen=HISTORY_MESSAGES // 2))
    result = dict.fromkeys(("receipts", "matched", "publications", "failures", "tokens", "adjacent"), 0)
    result.update(first_exact=None, first_family=None, progress_tools=[], provider_stops=0)
    progress = set()
    for line in journal.read_text(encoding="utf-8").splitlines():
        if not line.startswith('{"kind"'):
            continue
        event = json.loads(line)
        scope = event.get("task_id"), event.get("turn_id"), event.get("agent")
        if event["kind"] == "model_failed" and not event["retrying"]:
            result["provider_stops"] += 1
        if event["kind"] == "model_finished":
            model[scope] = (event.get("usage") or {}).get("total_tokens", 0)
        if event["kind"] != "tool_result":
            continue
        receipt = event["receipt"]
        name = receipt["tool"]
        data = receipt.get("data") or {}
        args = calls.get(receipt["call_id"])
        used = model.pop(scope, 0)
        result["receipts"] += 1
        result["matched"] += args is not None
        if receipt["ok"] and isinstance(data, dict) and data.get("status") in (None, "ok"):
            progress.add(name)
        if event["agent"] != "analyst":
            continue
        result["publications"] += name == PUBLISH
        if name == PUBLISH and receipt.get("error", {}).get("code") == ERROR:
            result["failures"] += 1
            result["tokens"] += used
            if not isinstance(args, dict) or not {"expected_revision", "draft_revision"} <= args.keys():
                continue
            # The archives predate per-attempt dependency snapshots. These are requested inputs.
            family = (name, ERROR, args["expected_revision"], args["draft_revision"])
            exact = (*family, signature(args))
            if previous.get(scope) == exact:
                result["adjacent"] += 1
                if result["first_exact"] is None:
                    result["first_exact"] = result["failures"]
            previous[scope] = exact
            raw = json.dumps(args)
            call = {"id": receipt["call_id"], "function": {"name": name, "arguments": raw}}
            observed = receipt | {"error": receipt["error"] | {
                "scope": {"expected_revision": args["expected_revision"], "draft_revision": args["draft_revision"]},
            }}
            feedback = failure_feedback(history[scope], call, event["agent"], observed["error"])
            if result["first_family"] is None and feedback and feedback["kind"] == "repeated_precondition_failure":
                result["first_family"] = result["failures"]
            history[scope].appendleft((raw, observed))
        else:
            previous.pop(scope, None)
            wrote = isinstance(data, dict) and {"key", "revision"} <= data.keys()
            if receipt["ok"] and (wrote or name in ("read_state", "read_brief_draft")):
                history[scope].clear()
    result["progress_tools"] = sorted(progress)
    return result


def verify(report):
    totals, stages = report["totals"], report["stages"]
    assert totals == {"databases": 11, "checkpoints": 2498, "stages": 19, "receipts": 834, "matched": 834,
                      "publications": 186, "failures": 176, "tokens": 4621798, "adjacent": 43}, totals
    assert {stage for stage, row in stages.items() if row["first_family"]} == FAILURE_CASES.keys()
    for stage, expected in FAILURE_CASES.items():
        row = stages[stage]
        assert (row["failures"], row["first_exact"], row["first_family"]) == expected, stage
    for stage, tools in PROGRESS_CASES.items():
        assert tools <= set(stages[stage]["progress_tools"]), stage
    assert stages["county-authorized/05-provider-retry"]["provider_stops"] == 1
    assert stages["county-authorized/05-provider-retry"]["receipts"] == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = replay(args.source)
    verify(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["totals"]))


if __name__ == "__main__":
    main()
