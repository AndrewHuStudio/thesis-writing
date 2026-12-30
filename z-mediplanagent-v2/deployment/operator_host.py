"""Local operator for private, project-bound research installations.

This module is never copied into the application release. The installed Core
uses its ordinary pinned-manifest, signature, disclosure and budget checks.
"""
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

from app.cli import ROOT
from app.launch import assemble, build_sources, launch, version
from core.authority import design_review, wait_review
from core.data import Denied, decode, encode, fingerprint, require
from core.host import MODEL, SERVICE, service
from core.budget import validate_limits
from core.supplements import validate_history


HOME = ROOT / "workspace" / "local-host"
BASE = "https://" + SERVICE + "/v1"
ENDPOINT = BASE + "/chat/completions"


def connection(text, *, sending):
    """Read three literal fields only. No expansion, inherited secrets or tracing."""
    fields = {}
    names = {"BaseURL", "AGENT_MODEL"}
    if sending:
        names.add("API_KEY")
    for line in text.splitlines():
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in names:
            continue
        require(key not in fields, "duplicate_setting")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        fields[key] = value
    require(fields.get("BaseURL") in (BASE, BASE + "/") and fields.get("AGENT_MODEL") == MODEL,
            "wrong_service")
    service(ENDPOINT, MODEL)
    key = fields.get("API_KEY")
    if sending:
        require(key and key.isascii() and key.isprintable() and not any(c.isspace() for c in key),
                "invalid_credentials")
    return ENDPOINT, key


def settings(*, sending=False):
    path = ROOT.parent / ".env"
    require(path.is_file() and path.resolve() == path and path.stat().st_nlink == 1
            and path.stat().st_size <= 65536, "invalid_settings")
    return connection(path.read_text("utf-8-sig"), sending=sending)


def private_directory(path):
    if sys.platform != "win32":
        path.chmod(0o700)
        require(path.stat().st_uid == os.geteuid() and path.stat().st_mode & 0o777 == 0o700, "unsafe_install")
        return
    import ntsecuritycon
    import win32api
    import win32security as security

    token_handle = security.OpenProcessToken(win32api.GetCurrentProcess(), security.TOKEN_QUERY)
    user = security.GetTokenInformation(token_handle, security.TokenUser)[0]
    acl = security.ACL()
    flags = security.OBJECT_INHERIT_ACE | security.CONTAINER_INHERIT_ACE
    acl.AddAccessAllowedAceEx(security.ACL_REVISION, flags, ntsecuritycon.FILE_ALL_ACCESS, user)
    security.SetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT,
                                  security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
                                  None, None, acl, None)


def digest_tree(release):
    require(release.is_dir() and release.resolve() == release, "release_changed")
    files = {}
    for path in release.rglob("*"):
        require(path.resolve() == path, "release_changed")
        if path.is_file():
            require(path.stat().st_nlink == 1, "release_changed")
            files[path.relative_to(release).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return files


def assemble_release(release, manifest):
    for source in build_sources():
        target = release / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    require(fingerprint(digest_tree(release)) == version(), "source_changed")
    raw = encode(manifest)
    (release / "core/host.json").write_bytes(raw)
    # Pin the operator's public manifest and use the live, verified knowledge
    # directory. Never create a second, independently revocable evidence index.
    for name, old, new in (
        ("core/host.py", "HOST_SHA256: str | None = None",
         f'HOST_SHA256: str | None = "{sha256(raw).hexdigest()}"'),
        ("shared/medigraph.py", "REPOSITORY = Path(__file__).resolve().parents[2]",
         f"REPOSITORY = Path({str(ROOT.parent)!r})"),
        ("shared/knowledge.py", 'ROOT = Path(__file__).resolve().parents[1] / "workspace" / "knowledge"',
         f'ROOT = Path({str(ROOT / "workspace/knowledge")!r})'),
    ):
        path = release / name
        text = path.read_bytes().decode()
        require(text.count(old) == 1, "incompatible_release")
        path.write_bytes(text.replace(old, new).encode())
    files = digest_tree(release)
    files.pop("core/host.json")
    return fingerprint(files)


def project_directory(home, project):
    require(type(project) is str and re.fullmatch("[a-f0-9]{64}", project), "invalid_project")
    return home / project


def add_project(home, review, *, design=False, service_trials=False):
    """Reuse the original host, key and journal for a distinct reviewed project."""
    target = project_directory(home, review["project"])
    primary = open_install(home)
    require(review["project"] != primary["scope"]["project"], "project_already_started")
    return install(target, review, parent=primary, design=design, service_trials=service_trials)


def _approved(target, review, design, *, service_trials=False):
    require(not service_trials or design, "invalid_scope")
    """Validate the review before creating any host files or external keychain item."""
    require(target.resolve() == target and not target.exists(), "already_installed")
    fields = review.get("scope_preview")
    require(type(fields) is dict, "review_changed")
    project = review["project"]
    require(type(project) is str and re.fullmatch("[a-f0-9]{64}", project), "invalid_project")
    build = version()
    _, catalog, _ = assemble()
    if design:
        approved, _ = design_review(catalog, project_view=fields.get("project_view"),
                                    service_trials=service_trials)
        require(review.get("status") == "offline_checked" and review.get("authorized") is False
                and set(review.get("outbound", {})) == set(approved["tools"]), "review_changed")
    else:
        require(fields.get("stop_after") == "wait_for_user", "review_changed")
        approved, _ = wait_review(fields["evidence"], catalog, planning="plan_demand" in fields["tools"]["Analyst"])
    approved.update(build=build, project=project, model=MODEL)
    require(review["build"] == build and encode(approved) == encode(fields), "review_changed")
    return approved


def _release(target, approved, parent=None):
    """Build a reviewed private release. The issuer stays out of the application tree."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    build, project = approved["build"], approved["project"]
    if parent is None:
        issuer = Ed25519PrivateKey.generate()
        manifest = dict(publisher=issuer.public_key().public_bytes_raw().hex(), subject=uuid4().hex,
                        endpoint=ENDPOINT, model=MODEL, state_root=str(target))
    else:
        require(target.parent == Path(parent["root"]) and target.name == project, "invalid_project")
        manifest = decode((target.parent / "release/core/host.json").read_bytes())
    target.mkdir(mode=0o700)
    private_directory(target)
    release = target / "release"
    approved["build"] = assemble_release(release, manifest)
    require(version() == build, "source_changed")
    record = dict(scope=approved, subject=manifest["subject"], job=uuid4().hex,
                  root=str(target), files=digest_tree(release))
    if parent is None:
        record["issuer"] = issuer.private_bytes_raw().hex()
    return record


def install(target, review, *, parent=None, design=False, service_trials=False):
    """Provision a new project once. Existing keys and ledgers are never replaced."""
    require(sys.platform in ("win32", "darwin"), "unsupported_platform")
    approved = _approved(target, review, design, service_trials=service_trials)
    # A fresh checkout does not contain the ignored workspace directory.
    target.parent.mkdir(mode=0o700, exist_ok=True)
    if sys.platform == "darwin":
        from deployment.macos_vault import keychain_key, protect
        key = keychain_key(target, create=True)
    record = _release(target, approved, parent)
    if sys.platform == "darwin":
        protect(target, encode(record), key)
    else:
        import win32crypt
        protected = win32crypt.CryptProtectData(encode(record), None, None, None, None, 1)
        # Activate only after flushing the encrypted record. Do not move open Windows directories.
        pending = target / "operator.pending"
        with pending.open("xb") as stream:
            stream.write(protected)
            stream.flush()
            os.fsync(stream.fileno())
        pending.rename(target / "operator.dpapi")
    return dict(status="installed", build=record["scope"]["build"], job=record["job"], attempts=0)


def open_install(target):
    if sys.platform == "darwin":
        from deployment.macos_vault import unlock
        stored = unlock(target)
    else:
        require(sys.platform == "win32", "unsupported_platform")
        import win32crypt
        path = target / "operator.dpapi"
        require(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1, "missing_install")
        stored = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1]
    record = decode(stored)
    require(record["root"] == str(target) and record["files"] == digest_tree(target / "release"),
            "release_changed")
    if "issuer" not in record:
        require(target.name == record["scope"]["project"], "wrong_project")
        primary = open_install(target.parent)
        require(primary["subject"] == record["subject"]
                and primary["files"]["core/host.json"] == record["files"]["core/host.json"], "host_changed")
        record["issuer"] = primary["issuer"]
    return record


def invoke(target, action, data, *, key=None):
    """Call the installed public entry, never import host code into the issuer."""
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
    if key is not None:
        require(action in ("run", "resume"), "invalid_action")
        env["MEDIPLAN_V2_API_KEY"] = key
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", ".", action, "--stdin"],
                            input=encode(data), capture_output=True, cwd=target / "release", env=env)
    if result.returncode:
        require(result.returncode == 2, "execution_failed")
        rejection = decode(result.stderr)
        require(rejection.get("status") == "refused", "execution_failed")
        raise Denied(rejection["reason"])
    return decode(result.stdout)


def _signed_preflight(target, record, endpoint, action, payload, revision, limit, *,
                      task_limit=None, token_pause=None, autonomous=False):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    scope = record["scope"].copy()
    require(type(payload) is dict and set(payload) in ({"project"}, {"project", "supplements"})
            and fingerprint({"project": payload["project"]}) == scope["project"], "wrong_project")
    require(type(revision) is int and revision >= 0, "invalid_admission")
    if limit is None:
        limit = task_limit
    validate_limits(limit, task_limit, token_pause, autonomous=autonomous)
    if autonomous:
        scope["autonomous"] = True
    if task_limit is not None:
        scope["task_limit"] = task_limit
    if token_pause is not None:
        scope["token_pause"] = token_pause
    operation = "resume" if revision else "run"
    require(action in ("preflight", operation), "invalid_action")
    if "supplements" in payload:
        require(operation == "resume", "invalid_start")
        scope["supplements"] = validate_history(payload["supplements"])
    scope.update(job=record["job"], decision=uuid4().hex, subject=record["subject"], endpoint=endpoint,
                 expires=int(time()) + 600, action=operation, revision=revision, limit=limit)
    issuer = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(record["issuer"]))
    envelope = dict(scope=scope, signature=issuer.sign(encode(scope)).hex())
    data = payload | {"authorization": envelope}
    require(len(encode(data)) <= 200000, "input_too_large")
    result = invoke(target, "preflight", data)
    require(result.get("status") == "preflight_checked" and result["build"] == scope["build"]
            and result.get("autonomous", False) is autonomous
            and result.get("service_trials", False) is scope.get("service_trials", False)
            and result["project"] == scope["project"] and result["action"] == operation
            and set(result["outbound"]) == set(scope["tools"]), "preflight_failed")
    return result, data


def verify(payload, *, service_trials=False):
    """Sign only an isolated design preflight. Never access the installed issuer, keys or journal."""
    require(type(payload) is dict and set(payload) == {"project"}, "expected_project")
    review = launch("check", payload, design=True, service_trials=service_trials)
    scratch = ROOT / "workspace" / "temp"
    require(scratch.resolve() == scratch, "unsafe_install")
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="verify-", dir=scratch) as folder:
        target = Path(folder) / "host"
        record = _release(target, _approved(target, review, design=True, service_trials=service_trials))
        result, _ = _signed_preflight(target, record, ENDPOINT, "preflight", payload, 0, None, autonomous=True)
        require(result["outbound"] == review["outbound"] and result["attempts"] == 0
                and result["admitted"] is False and not (target / "state").exists(), "preflight_failed")
    return result | {"temporary": True, "source_build": review["build"]}


def request(target, action, payload, revision, limit, *, task_limit=None, token_pause=None, autonomous=False):
    require(action in ("preflight", "run", "resume"), "invalid_action")
    require(not (ROOT / "workspace/STOP").exists() and not (HOME / "STOP").exists(), "stopped")
    record = open_install(target)
    endpoint, _ = settings()
    result, data = _signed_preflight(target, record, endpoint, action, payload, revision, limit,
                                     task_limit=task_limit, token_pause=token_pause, autonomous=autonomous)
    if action == "preflight":
        return result
    require(not (ROOT / "workspace/STOP").exists() and not (HOME / "STOP").exists(), "stopped")
    require(digest_tree(target / "release") == record["files"], "release_changed")
    _, key = settings(sending=True)
    return invoke(target, action, data, key=key)
