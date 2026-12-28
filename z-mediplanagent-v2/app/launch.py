"""The application owns commission keys, registration, local sources, and command status."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from app.cli import ROOT
from app.commission import parse
from app.requirements import bind
from core.attempts import DOCUMENTS
from core.authority import Permissions, authenticate, validate
from core.data import Denied, decode, fingerprint, require
from core.host import journal_path, trusted_host

PACKAGES = ("app", "core", "agents", "tools", "layout_engine")
ORIGINAL_SHA256 = "8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891"


def version():
    from tools.medigraph import ASSET, ASSET_HASH
    require(ASSET == ROOT / "tools/assets/frequency.json" and ASSET.is_file(), "asset_unavailable")
    sources = [ROOT / "__main__.py", ROOT / "requirements.txt", ASSET]
    for folder in (*PACKAGES, "prompts"):
        base = ROOT / folder
        require(base.resolve() == base, "unsafe_source")
        sources.extend(base.rglob("*.md" if folder == "prompts" else "*.py"))
    pins = {}
    for path in sources:
        require(path.resolve(strict=True) == path and path.stat().st_nlink == 1, "unsafe_source")
        pins[path.relative_to(ROOT).as_posix()] = sha256(path.read_bytes()).hexdigest()
    require(pins["tools/assets/frequency.json"] == ASSET_HASH, "asset_mismatch")
    for name, module in tuple(sys.modules.items()):
        if name.partition(".")[0] in PACKAGES:
            source = getattr(module, "__file__", None)
            require(source and Path(source).is_relative_to(ROOT) and
                    Path(source).relative_to(ROOT).as_posix() in pins,
                    "foreign_module")
    return fingerprint(pins)


def assemble():
    require((ROOT / "agents/__init__.py").is_file(), "roles_not_ready")
    from agents import build_roles
    from core.engine import catalog
    roles = build_roles()
    names = catalog(roles)
    prompts = {}
    for name, role in roles.items():
        require(set(role.reads) <= DOCUMENTS and set(role.writes) <= DOCUMENTS - {"project"}, "wrong_role_keys")
        path = ROOT / "prompts" / role.prompt
        require(path.resolve().is_relative_to(ROOT / "prompts") and path.resolve() == path
                and path.suffix == ".md" and path.is_file(), "prompt_not_ready")
        prompts[name] = path.read_text("utf-8").strip()
        require(prompts[name], "empty_prompt")
    return roles, names, prompts


def launch(action, payload):
    require(type(payload) is dict, "invalid_input")
    if action == "receipt":
        from app.results import read_terminal
        require(set(payload) == {"job_id"}, "invalid_identifier")
        return read_terminal(payload["job_id"])
    require(action in ("run", "resume", "check", "preflight"), "invalid_action")
    if action != "check":
        payload = payload.copy()
        envelope = payload.pop("authorization", None)
        host, scope = authenticate(envelope)
        require(not (host.root / "STOP").exists(), "stopped")
    project = parse(payload)
    initial = {"project": project}
    require(not (ROOT / "workspace/STOP").exists(), "stopped")
    build = version()
    roles, catalog, prompts = assemble()
    from core.engine import describe
    from core.provider import execution, preview
    from core.runtime import collaborate
    from core.store import MAX_REQUESTS
    require(version() == build, "source_changed")
    if action == "check":
        try:
            trusted_host()
            host_status = "bound"
        except Denied as error:
            host_status = str(error)
        try:
            outbound = preview(roles, prompts, Permissions(catalog, False), project)
        except Denied as error:
            outbound = {"reason": str(error)}
        # Same deterministic binding as the registered Analyst tools. Never
        # accept a client-provided list or put the local evidence on the wire.
        contract = bind(project, 1)
        return {"status": "offline_checked", "build": build, "project": fingerprint(initial),
                "requirements": {"digest": fingerprint(contract), "hard": len(contract["hard"]),
                                 "unresolved": len(contract["unresolved"])},
                "host": host_status, "authorized": False, "outbound": outbound,
                "roles": {name: [tool["function"]["name"] for tool in describe(role, catalog)]
                          for name, role in roles.items()}, "physical_limit": MAX_REQUESTS, "attempts": 0}
    if action == "preflight":
        permissions = validate(host, scope, scope.get("action"), fingerprint(initial), build, catalog)
        journal_path(host, scope["action"])
        outbound = preview(roles, prompts, permissions, project)
        require(version() == build and trusted_host() == host, "source_changed")
        return {"status": "preflight_checked", "build": build, "project": fingerprint(initial),
                "action": scope["action"], "outbound": outbound, "attempts": 0, "admitted": False}
    with execution(envelope, action, initial, version, build, catalog, roles, prompts) as resources:
        session, permissions, guard, complete = resources
        try:
            report = collaborate(roles, prompts, project["commission"], session, permissions, guard, complete)
        except Denied as error:
            if str(error) != "no_progress":
                raise
            receipt = session.journal.read_terminal(session.job)
            return {**session.status(), "status": "blocked", "receipt_id": receipt["receipt_id"],
                    **receipt["stop"]}
        status = session.status()
        if status.get("terminal"):
            receipt = session.journal.read_terminal(session.job)
            status.update(status=receipt["terminal"], receipt_id=receipt["receipt_id"])
            if receipt["terminal"] == "selected":
                selection = session.journal.read_selection(receipt["receipt_id"], build)["selection"]
                status.update(selection_status=selection["status"], completed=selection["completed"],
                              pending=selection["pending"], candidate_id=selection["candidate_id"],
                              slot=receipt["slot"])
        else:
            status["status"] = "lead_returned"
        return {"task": report["task"], **status}


def execute(command, stdin, example=None):
    try:
        require(stdin or command == "check", "stdin_required")
        if example is not None:
            require(example == "five-specialties" and command == "check" and not stdin, "invalid_example")
            source = ROOT / "examples/commission_five_specialties.json"
            require(source.is_file() and source.resolve() == source and source.stat().st_nlink == 1,
                    "unsafe_source")
            raw = source.read_bytes()
            require(sha256(raw).hexdigest() == ORIGINAL_SHA256, "example_changed")
        else:
            raw = sys.stdin.buffer.read(200_001) if stdin else (ROOT / "examples/commission.json").read_bytes()
        require(len(raw) <= 200_000, "input_too_large")
        result = launch(command, decode(raw))
    except Exception as error:
        reason = "dependency_missing" if isinstance(error, ImportError) else "execution_failed"
        if isinstance(error, Denied):
            reason = str(error)
        failure = {"status": "refused", "reason": reason}
        if reason == "invalid_arguments":
            from core.validation import InvalidArguments
            if type(error) is InvalidArguments:
                failure["issues"] = error.issues
        print(json.dumps(failure), file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0
