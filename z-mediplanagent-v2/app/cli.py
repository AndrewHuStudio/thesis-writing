"""Offline intake and local LangGraph runs. Only explicit run/resume can send to DS1."""
import argparse
import os
from pathlib import Path
import re
import sys

from app.commission import check, commissioning, intake, review_text
from infrastructure.data import Denied, decode, encode, require

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "workspace" / "langgraph"


def emit(value):
    print(encode(value).decode(), flush=True)


def tests():
    import unittest
    suite = unittest.TestLoader().discover(str(ROOT / "tests"), pattern="test*.py")
    return int(not suite.countTestCases() or not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


def inputs(args):
    if args.brief:
        return intake(args.brief, args.site)["project"], {}
    require(not args.site, "use_site_with_brief")
    raw = Path(args.input).read_bytes()
    require(len(raw) <= 400_000, "input_too_large")
    info = decode(raw)
    require(isinstance(info, dict), "invalid_input")
    if set(info) == {"project"}:
        return info["project"], {}
    require({"commission", "site"} <= info.keys() <=
            {"commission", "site", "requirements", "access_rules", "journeys"}, "invalid_input")
    project = dict(commission=info.pop("commission"), layout_site=info.pop("site"))
    return project, info


def prepare(args):
    from graph.state import initial
    project, extra = inputs(args)
    public = commissioning(project)
    require(args.mode != "design" or public.get("layout_site"), "site_required")
    from app.constraints import validate
    validate(extra)
    return initial(public["commission"], public.get("layout_site", {}), extra.get("requirements", []),
                   args.mode, extra.get("access_rules"), extra.get("journeys"))


def run(args):
    from app.session import execute
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.thread), "invalid_thread")
    folder = RUNS / args.thread
    require(not folder.is_symlink() and not RUNS.is_symlink(), "invalid_directory")
    if args.command in ("run", "resume"):
        require(args.allow_ds1, "review_input_then_use_allow_ds1")
    start = None
    if args.command == "run":
        start = prepare(args)
        require(not folder.exists(), "thread_exists")
        folder.mkdir(mode=0o700, parents=True)
        (folder / "mode").write_text(args.mode, encoding="ascii")
    require((folder / "mode").is_file(), "unknown_thread")
    if args.command in ("stop", "pause"):
        (folder / args.command).touch()
        emit({"thread": args.thread, "requested": args.command})
        return 0
    if getattr(args, "reply", None):
        args.reply = review_text(args.reply)
    summary = execute(folder, args, start)
    emit(summary)
    return 0


def main():
    # Never inherit optional external tracing for local design tasks.
    for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[key] = "false"
    if sys.argv[1:2] == ["knowledge"]:
        from services.knowledge import main as knowledge
        return knowledge(sys.argv[2:])
    parser = argparse.ArgumentParser(description="MediPlan · LangGraph · DS1", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("test")
    commands.add_parser("knowledge", help="knowledge status | find QUERY | inspect ID | search QUERY | read ID | import DIR")
    for name in ("check", "intake", "run", "resume", "status", "stop", "pause", "draw"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        if name in ("run", "check", "intake"):
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--input", help="project JSON or independent example")
            group.add_argument("--brief", help="text, Markdown, DOCX or PDF")
            cmd.add_argument("--site", help="DXF or site JSON")
        if name == "run":
            cmd.add_argument("--mode", choices=("solo", "brief", "design"), default="design")
        if name not in ("check", "intake"):
            cmd.add_argument("thread")
        if name in ("run", "resume"):
            cmd.add_argument("--allow-ds1", action="store_true", help="authorize reviewed input and paid DS1 calls")
            cmd.add_argument("--pause-after", choices=("lead", "analyst", "topology", "layout", "receive"))
        if name == "resume":
            cmd.add_argument("--reply", help="clarification for an interrupted graph")
    args = parser.parse_args()
    try:
        if args.command == "test":
            return tests()
        if args.command in ("check", "intake"):
            from app.constraints import validate
            project, extra = inputs(args)
            validate(extra)
            report = check({"project": project})
            emit(report if args.command == "check" else {"project": project} if not extra else
                 dict(commission=project["commission"], site=project["layout_site"], **extra))
            return 0
        return run(args)
    except Denied as exc:
        emit({"error": str(exc)})
        return 2
    except (OSError, UnicodeError):
        emit({"error": "local_io_error"})
        return 2
    except KeyboardInterrupt:
        emit({"error": "interrupted_check_status_before_resume"})
        return 130
