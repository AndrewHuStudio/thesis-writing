"""The application owns commission keys, registration, local sources, and command status."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from app.cli import ROOT
from app.commission import parse
from shared.requirements import bind
from core.attempts import DOCUMENTS, IO_STAGES, TRANSPORT_ERRORS
from core.authority import Permissions, authenticate, design_review, validate, wait_review
from core.budget import PauseRequested
from core.data import Denied, decode, fingerprint, require
from core.host import MODEL, deployment_status, journal_path, trusted_host
from core.supplements import current
from core.project_view import commissioning

PACKAGES = ("app", "core", "agents", "shared")
TRANSPORT_REASONS = {"transport_error", *(code for _, code in TRANSPORT_ERRORS)}
ORIGINAL_SHA256 = "8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891"


def build_sources():
    """The installer and the runtime hash exactly the same set of files."""
    from shared.medigraph import ASSET
    require(ASSET == ROOT / "shared/assets/frequency.json" and ASSET.is_file(), "asset_unavailable")
    sources = [ROOT / "__main__.py", ROOT / "requirements.txt", ASSET]
    for folder in (*PACKAGES, "prompts"):
        base = ROOT / folder
        require(base.resolve() == base, "unsafe_source")
        sources.extend(base.rglob("*.md" if folder == "prompts" else "*.py"))
    return sources


def version():
    from shared.medigraph import ASSET_HASH
    pins = {}
    for path in build_sources():
        require(path.resolve(strict=True) == path and path.stat().st_nlink == 1, "unsafe_source")
        pins[path.relative_to(ROOT).as_posix()] = sha256(path.read_bytes()).hexdigest()
    require(pins["shared/assets/frequency.json"] == ASSET_HASH, "asset_mismatch")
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


def _sealed_transport_failure(journal, job, reason):
    """Only attribute a failure to the current admission's last committed request."""
    usage = journal.usage(job)
    if (usage.get("terminal") != "blocked" or usage.get("state") != "sealed"
            or not usage.get("admissions") or not usage["admissions"][-1]["reserved"]
            or not usage.get("steps")):
        return None
    receipt = journal.read_terminal(job)
    if (receipt.get("job_id") != job or not receipt.get("steps") or "stop" in receipt
            or any(receipt[key] != usage[key] for key in ("terminal", "attempts", "revision"))):
        return None
    step, last = receipt["steps"][-1], usage["steps"][-1]
    fields = ("sequence", "role", "delivery", "phase", "reason", "outcome")
    if (step.get("sequence") != receipt["attempts"] or step.get("outcome") != "failed"
            or step.get("reason") != reason or step.get("phase") not in IO_STAGES | {"pre_request", "close"}
            or any(key not in step or step[key] != last.get(key) for key in fields)):
        return None
    return dict(status="blocked", terminal="blocked", state="sealed", receipt_id=receipt["receipt_id"],
                attempts=receipt["attempts"], revision=receipt["revision"], role=step["role"],
                sequence=step["sequence"], reason=reason, phase=step["phase"], delivery=step["delivery"],
                response_read=step.get("timing", {}).get("response_read", "unknown"),
                retryable=False, resumable=False)


def launch(action, payload, *, wait_evidence=None, planning=False, design=False, service_trials=False):
    require(type(payload) is dict, "invalid_input")
    require(wait_evidence is None or action == "check", "invalid_action")
    require(not design or (action == "check" and wait_evidence is None), "invalid_action")
    require(not planning or wait_evidence, "evidence_required")
    require(not service_trials or design, "invalid_action")
    if action == "view":
        project = parse(payload)
        require("source_sha256" in project and "layout_site" in project, "survey_required")
        return commissioning(project, survey=True)
    if action in ("receipt", "usage"):
        from app.results import read_terminal, usage
        require(set(payload) == {"job_id"}, "invalid_identifier")
        return (read_terminal if action == "receipt" else usage)(payload["job_id"])
    require(action in ("run", "resume", "check", "preflight"), "invalid_action")
    payload = payload.copy()
    if action != "check":
        envelope = payload.pop("authorization", None)
        host, scope = authenticate(envelope)
        require(not (host.root / "STOP").exists(), "stopped")
    require("supplements" not in payload or payload["supplements"] is not None, "invalid_supplements")
    supplements = payload.pop("supplements", None)
    initial = {"project": parse(payload)}
    project = current(initial["project"], supplements)
    require(not (ROOT / "workspace/STOP").exists(), "stopped")
    build = version()
    roles, catalog, prompts = assemble()
    from core.engine import turn_tools
    from core.provider import execution, preview
    from core.runtime import collaborate
    require(version() == build, "source_changed")
    if action == "check":
        try:
            trusted_host()
            host_status = "bound"
        except Denied as error:
            host_status = str(error)
        report = dict(status="offline_checked", build=build, project=fingerprint(initial),
                      host=host_status, deployment=deployment_status(), authorized=False,
                      physical_limit=None, attempts=0)
        if design or wait_evidence is not None:
            if design:
                view = None
                if "source_sha256" in project and "layout_site" in project:
                    public = commissioning(initial["project"], survey=True)
                    view = fingerprint(public)
                    report["source_review"] = dict(
                        text_changed=public["commission"] != project["commission"],
                        vertices={k: len(public["layout_site"][k])-1 for k in ("redline", "buildable")})
                fields, permissions = design_review(catalog, project_view=view, service_trials=service_trials)
            else:
                fields, permissions = wait_review(wait_evidence, catalog, planning=planning)
            fields.update(build=build, project=report["project"], model=MODEL)
            if supplements:
                fields["supplements"] = fingerprint(supplements)
            report["scope_preview"] = fields
            report["outbound"] = preview(roles, prompts, permissions, project)
        else:
            report["optional_tools"] = {"discuss": [name for name in roles if name != "Lead"]}
            permissions = Permissions(catalog, False)
            try:
                if "source_sha256" in project and "layout_site" in project:
                    digest = fingerprint(commissioning(initial["project"], survey=True))
                    permissions = Permissions(catalog, False, project_view=digest)
                report["outbound"] = preview(roles, prompts, permissions, project)
            except Denied as error:
                report["outbound"] = {"reason": str(error)}
        report["roles"] = {name: [t["function"]["name"] for t in turn_tools(roles[name], permissions)]
                           for name in permissions.tools}
        # Same deterministic binding as the registered Analyst tools. Never
        # accept a client-provided list or put the local evidence on the wire.
        contract = bind(project, 1 + len(supplements or ()))
        intake = {}
        if supplements:
            intake.update(supplements=fingerprint(supplements), project_version=contract["version"])
        if "source_sha256" in project and wait_evidence is None and not design:
            site = project.get("layout_site")
            intake.update(source_sha256=project["source_sha256"], contract=contract,
                          site_status="supplied" if site else "required_for_geometry",
                          site_digest=fingerprint(site) if site else None,
                          missing_site=[] if site else ["units", "redline", "buildable", "entrances"])
        require(build == version(), "source_changed")
        return {**report, **intake,
                "requirements": {"digest": fingerprint(contract), "hard": len(contract["hard"]),
                                 "unresolved": len(contract["unresolved"]),
                                 **({"conflicts": len(contract.get("conflicts", []))}
                                    if intake or wait_evidence is not None or design else {})}}
    if action == "preflight":
        permissions = validate(host, scope, scope.get("action"), fingerprint(initial), build, catalog,
                               supplements=supplements)
        journal_path(host, scope["action"])
        outbound = preview(roles, prompts, permissions, project)
        require(version() == build and trusted_host() == host, "source_changed")
        return {"status": "preflight_checked", "build": build, "project": fingerprint(initial),
                **({"autonomous": True} if permissions.autonomous else {}),
                **({"service_trials": True} if permissions.service_trials else {}),
                **({"supplements": permissions.supplements} if supplements else {}),
                "action": scope["action"], "outbound": outbound, "attempts": 0, "admitted": False}
    with execution(envelope, action, initial, version, build, catalog, roles, prompts,
                   supplements=supplements) as resources:
        session, permissions, guard, complete = resources
        try:
            report = collaborate(roles, prompts, project["commission"], session, permissions, guard, complete)
        except PauseRequested as pause:
            return {**session.status(), "status": "paused", "state": "paused", "pause": pause.reason,
                    **({"trigger": pause.trigger} if pause.trigger else {})}
        except Denied as error:
            if str(error) in TRANSPORT_REASONS:
                failure = _sealed_transport_failure(session.journal, session.job, str(error))
                if failure:
                    return failure
            if str(error) != "no_progress":
                raise
            receipt = session.journal.read_terminal(session.job)
            return {**session.status(), "status": "blocked", "state": "sealed", "receipt_id": receipt["receipt_id"],
                    **receipt["stop"]}
        status = session.status()
        if status.get("terminal"):
            receipt = session.journal.read_terminal(session.job)
            status.update(status=receipt["terminal"], state="sealed", receipt_id=receipt["receipt_id"])
            if receipt["terminal"] == "gaps_reported":
                status["feedback"] = receipt["feedback"]
            if receipt["terminal"] == "selected":
                selection = session.journal.read_selection(receipt["receipt_id"], build)["selection"]
                status.update(selection_status=selection["status"], completed=selection["completed"],
                              pending=selection["pending"], candidate_id=selection["candidate_id"],
                              slot=receipt["slot"])
        elif status.get("state") == "waiting_user":
            status["status"] = "waiting_user"
        else:
            status["status"] = "lead_returned"
        return {"task": report["task"], **status}


def execute(command, stdin, example=None, *, wait_evidence=None, planning=False, design=False, service_trials=False):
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
        result = launch(command, decode(raw), wait_evidence=wait_evidence, planning=planning, design=design,
                        service_trials=service_trials)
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
