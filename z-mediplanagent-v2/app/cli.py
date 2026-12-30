"""Command-line composition for MediPlan V2."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tests():
    import unittest
    suite = unittest.TestLoader().discover(str(ROOT / "tests"), pattern="test*.py")
    if not suite.countTestCases():
        return 2
    return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


def main():
    if sys.argv[1:2] == ["draw"]:
        from app.drawing import main as draw
        return draw(sys.argv[2:])
    if sys.argv[1:2] == ["knowledge"]:
        from shared.knowledge import main as knowledge
        return knowledge(sys.argv[2:])
    parser = argparse.ArgumentParser(allow_abbrev=False, epilog="Also available: draw RECEIPT_ID, knowledge --help")
    parser.add_argument("command", choices=("intake", "view", "check", "preflight", "run", "resume", "receipt",
                                            "usage", "test"))
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--stdin", action="store_true")
    inputs.add_argument("--example", choices=("five-specialties",))
    inputs.add_argument("--brief")
    parser.add_argument("--site")
    reviews = parser.add_mutually_exclusive_group()
    reviews.add_argument("--wait-evidence", action="append", metavar="ID",
                         help="check only: preview the Lead/Analyst waiting stage with this local evidence ID")
    reviews.add_argument("--design", action="store_true",
                         help="check only: review four roles, feedback and selection without knowledge excerpts")
    parser.add_argument("--plan-demand", action="store_true", help="include Analyst demand planning in wait review")
    parser.add_argument("--service-trials", action="store_true",
                        help="review provisional opening hours and service rates in a design commission")
    args = parser.parse_args()
    if args.service_trials and not args.design:
        parser.error("--service-trials requires --design")
    if args.plan_demand and not args.wait_evidence:
        parser.error("--plan-demand requires --wait-evidence")
    if args.wait_evidence and args.command != "check":
        parser.error("--wait-evidence is available only for offline check")
    if args.design and args.command != "check":
        parser.error("--design is available only for offline check")
    if args.brief or args.site or args.command == "intake":
        if not args.brief or args.command not in ("intake", "view", "check"):
            parser.error("use intake/view/check --brief FILE [--site JSON_OR_DXF]")
        from app.commission import intake
        from app.launch import launch
        from core.data import Denied, encode
        try:
            payload = intake(args.brief, args.site)
            result = payload if args.command == "intake" else launch(
                args.command, payload, wait_evidence=args.wait_evidence, planning=args.plan_demand, design=args.design,
                service_trials=args.service_trials)
            sys.stdout.buffer.write(encode(result) + b"\n")
        except (Denied, OSError, ValueError, RecursionError) as exc:
            reason = str(exc) if isinstance(exc, Denied) else "invalid_source"
            print(json.dumps({"status": "refused", "reason": reason}), file=sys.stderr)
            return 2
        return 0
    if args.example and args.command != "check":
        parser.error("--example is available only for offline check")
    if args.command == "test":
        return tests()
    from app.launch import execute
    return execute(args.command, args.stdin, args.example, wait_evidence=args.wait_evidence,
                   planning=args.plan_demand, design=args.design, service_trials=args.service_trials)
