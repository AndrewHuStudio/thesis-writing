"""Command-line composition for MediPlan V2."""

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tests():
    import unittest
    suite = unittest.TestLoader().discover(str(ROOT / "tests"), pattern="test*.py")
    if not suite.countTestCases():
        return 2
    return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("command", choices=("check", "preflight", "run", "resume", "receipt", "test"))
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--stdin", action="store_true")
    inputs.add_argument("--example", choices=("five-specialties",))
    args = parser.parse_args()
    if args.example and args.command != "check":
        parser.error("--example is available only for offline check")
    if args.command == "test":
        return tests()
    from app.launch import execute
    return execute(args.command, args.stdin, args.example)
