"""Explicit local operator commands. The normal V2 CLI cannot provision or sign."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.data import Denied, decode, encode, require
from core.diagnostics import ADMISSION, before_request
from deployment.operator_host import HOME, add_project, install, invoke, open_install, project_directory, request, settings


def read_payload():
    data = sys.stdin.buffer.read(200001)
    require(len(data) <= 200000, "input_too_large")
    return decode(data)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--project", help="project digest returned by add, omit for the initial installation")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("install", "add"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--review", required=True, type=Path)
        command.add_argument("--service-trials", action="store_true")
        command.add_argument("--design", action="store_true", help="only accept the reviewed four-role design scope")
    verification = commands.add_parser("verify", help="isolated signed design preflight, without installation or transport")
    verification.add_argument("--stdin", action="store_true", required=True)
    verification.add_argument("--service-trials", action="store_true")
    for name in ("usage", "receipt"):
        commands.add_parser(name)
    for name in ("preflight", "run", "resume"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--stdin", action="store_true", required=True)
        command.add_argument("--limit", type=int, help="authorized requests for this admission")
        command.add_argument("--task-limit", type=int, help="immutable overall ceiling set at task creation")
        command.add_argument("--token-pause", type=int, help="pause after the reported token threshold")
        command.add_argument("--autonomous", action="store_true",
                             help="sign monitored serial execution, without requiring a request or token threshold")
        command.add_argument("--revision", required=name == "resume", type=int, default=0)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode, "isolated_python_required")
    if args.action == "verify":
        from deployment.operator_host import verify
        require(args.project is None, "invalid_project")
        return verify(read_payload(), service_trials=args.service_trials)
    require(sys.platform in ("win32", "darwin"), "unsupported_platform")
    if args.action in ("install", "add"):
        require(args.project is None, "invalid_project")
        settings()
        require(args.review.is_file() and args.review.stat().st_size <= 65536, "invalid_review")
        review = decode(args.review.read_bytes())
        operation = install if args.action == "install" else add_project
        return operation(HOME, review, design=args.design, service_trials=args.service_trials) | {
            "project": review["project"]}
    target = HOME if args.project is None else project_directory(HOME, args.project)
    if args.action in ("usage", "receipt"):
        return invoke(target, args.action, {"job_id": open_install(target)["job"]})
    return request(target, args.action, read_payload(), args.revision, args.limit,
                   task_limit=args.task_limit, token_pause=args.token_pause, autonomous=args.autonomous)


if __name__ == "__main__":
    try:
        output = main()
    except Exception as error:
        reason = str(error) if isinstance(error, Denied) else "local_host_failed"
        if isinstance(error, ImportError):
            reason = "dependency_missing"
        failure = dict(status="refused", reason=reason)
        if reason in ADMISSION:
            failure["diagnostic"] = before_request(reason)
        sys.stderr.buffer.write(encode(failure) + b"\n")
        raise SystemExit(2)
    sys.stdout.buffer.write(encode(output) + b"\n")
