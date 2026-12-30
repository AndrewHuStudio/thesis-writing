"""One authenticated, non-streaming HTTPS request per persisted debit."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPResponse, HTTPSConnection
from io import BufferedReader, RawIOBase
import os
from socket import SHUT_RDWR
from threading import Event, Timer
from time import monotonic, time
from urllib.parse import urlsplit

from .attempts import RequestScope, fixed_reason
from .authority import authenticate, validate
from .budget import PauseRequested
from .host import MODEL, journal_path, trusted_host
from .data import Denied, decode, encode, fingerprint, require
from .disclosure import Disclosure, evidence_fields, policies
from .dialogue import participants
from .handoff import delegation_goals
from .store import Journal, Snapshot
from .supplements import current

SOCKET_LIMIT = 60
RESPONSE_LIMIT = 1_000_000


def body(model, messages, tools, *, policy=None):
    require(type(policy) is Disclosure, "disclosure_denied")
    require(model == MODEL, "wrong_service")
    projected = policy.messages(messages, tools)
    payload = {"model": model, "messages": projected, "stream": False}
    if tools:
        payload["tools"] = tools
        if not policy.permissions.parallel:
            payload["parallel_tool_calls"] = False
    raw = encode(payload)
    require(len(raw) <= 1_000_000, "request_too_large")
    return raw


def reserve_request(session, role, attempt, raw):
    """The single pre-transport gate, shared by production and isolated counter tests."""
    scope = RequestScope.projected(role, raw)
    return session.reserve(role, attempt, sha256(raw).hexdigest(), scope=scope)


def preview(roles, prompts, permissions, project):
    """Serialize the initial view for each permitted role without opening any resources."""
    from .runtime import first_messages, task_context
    reports = {}
    require(set(participants(permissions.tools)) <= delegation_goals(roles["Lead"], permissions.tools).keys(),
            "missing_delegate_scope")
    if "layout_site" not in project and permissions.diagnostic_scope != "local":
        require(permissions.stop_after == "brief" or permissions.gap_stage, "site_required")
    if permissions.evidence:
        from shared.knowledge import read_many
        approved = read_many(permissions.evidence)
        if permissions.gap_stage:
            for row in approved.values():
                evidence_fields(row)
    for name, policy in policies(roles, prompts, permissions, project).items():
        role = roles[name]
        versions = {k: int(k == "project") for k in role.reads + role.writes}
        versions["project"] += len(project.get("supplements", ()))
        view = Snapshot("", {"project": project}, versions, role.writes, {}, {})
        task_id = fingerprint([name, project])[:32]
        goal = project["commission"]
        if permissions.gap_stage and name == "Analyst":
            require(len(policy.goals) == 1, "missing_delegate_scope")
            goal = policy.goals[0]
        elif permissions.project_view and name == "Analyst":
            # Estimate the larger of the actual initial assignments, before a draft exists.
            goals = delegation_goals(roles["Lead"], permissions.tools, available={"project"})
            if name in goals:
                goal = max(goals[name], key=lambda item: len(encode(item)))
        context = task_context(goal, view, name, task_id)
        raw = body(MODEL, first_messages(prompts[name], context), policy.tools, policy=policy)
        reports[name] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    return reports


class _ResponseStream(RawIOBase):
    """Observe the parser's own buffer fills, including a stalled first status line."""
    def __init__(self, raw, timing, elapsed):
        self.raw = raw
        self.timing = timing
        self.elapsed = elapsed
        self.eof = False

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.timing["response_read"] == "not_started":
            self.timing["response_read"] = "no_bytes"
        count = self.raw.readinto(buffer)
        if count and "first_byte_ms" not in self.timing:
            self.timing["first_byte_ms"] = self.elapsed()
            self.timing["response_read"] = "incomplete_headers"
        if count == 0:
            self.eof = True
        return count

    def close(self):
        if not self.closed:
            try:
                self.raw.close()
            finally:
                super().close()


def _getresponse(connection, timing, elapsed):
    timing["response_read"] = "unknown"
    if getattr(connection, "response_class", None) is not HTTPResponse:
        return connection.getresponse()

    stream = None

    def observed(sock, *args, **kwargs):
        nonlocal stream
        timing["response_read"] = "not_started"
        response = HTTPResponse(sock, *args, **kwargs)
        # HTTPResponse has just opened makefile("rb"). Nothing has been read yet.
        # Keep the same SocketIO (including TLS) under one default-sized buffer.
        if type(response.fp) is BufferedReader:
            stream = _ResponseStream(response.fp.detach(), timing, elapsed)
            response.fp = BufferedReader(stream)
        else:
            timing["response_read"] = "unknown"
        return response

    connection.response_class = observed
    try:
        response = connection.getresponse()
    finally:
        connection.response_class = HTTPResponse
    # http.client also accepts EOF instead of the final empty header line.
    if stream is not None and not stream.eof:
        timing["headers_ms"] = elapsed()
        timing["response_read"] = "complete_headers"
    return response


class _WindowTimeout(TimeoutError):
    """Our interrupt fired, as distinct from an operation raising TimeoutError."""


@contextmanager
def _bounded_io(sock, seconds):
    """Socket timeouts reset on progress. Bound the entire blocking operation too."""
    timed_out = Event()

    def interrupt():
        timed_out.set()
        try:
            sock.shutdown(SHUT_RDWR)
        except OSError:
            pass  # Already closed by the HTTP parser.

    sock.settimeout(seconds)
    alarm = Timer(seconds, interrupt)
    alarm.start()
    try:
        yield
    finally:
        alarm.cancel()
        alarm.join()
        if timed_out.is_set():
            raise _WindowTimeout() from None


def _exchange(session, sequence, guard, expires, open_connection, write, *, autonomous=False):
    """One confirmed debit. Only an observed HTTP response changes unknown to responded."""
    started = monotonic()
    valid_until = started + (expires - time())
    # Autonomous tools return a complete JSON document. Generation may delay
    # even the first header. Share the existing total deadline with body reads;
    # connection, write, body-idle and signed expiry limits remain in force.
    headers_by = started + 2 * SOCKET_LIMIT
    body_by = headers_by + SOCKET_LIMIT
    phase, delivery, status = "pre_request", "not_sent", None
    resources = ExitStack()
    timing = {"response_read": "not_started"}
    limits = {}

    def elapsed():
        return int((monotonic() - started) * 1000)

    def remaining(deadline, limit=SOCKET_LIMIT, *, stage=None):
        now = monotonic()
        valid = min(expires - time(), valid_until - now)
        window = "headers_window" if deadline == headers_by else "total_window"
        if valid <= 0 or deadline <= now:
            timing.update(timeout_source="authorization" if valid <= 0 else window, timeout_trigger="deadline")
            raise Denied("expired" if valid <= 0 else "timeout")
        seconds, source = min(((valid, "authorization"), (deadline - now, window), (limit, "socket")),
                              key=lambda item: item[0])
        if stage is not None:
            limits[stage] = dict(source=source, ms=int(seconds * 1000))
        return seconds

    def record(**changes):
        session.record(sequence, delivery=delivery, http_status=status,
                       elapsed_ms=elapsed(), timing=timing, limits=limits, **changes)

    try:
        guard()
        connection = open_connection(remaining(headers_by, stage="connect"))
        resources.callback(connection.close)
        remaining(headers_by)
        connection.auto_open = False  # No implicit second connection on write.
        phase = "connect"
        connection.connect()
        timing["connected_ms"] = elapsed()
        sock = connection.sock
        phase = "pre_request"
        guard()
        with _bounded_io(sock, remaining(headers_by, stage="write")):
            phase = "record_request"
            session.record(sequence, delivery="unknown")
            delivery = "unknown"
            phase = "write"
            remaining(headers_by)
            write(connection)
            timing["written_ms"] = elapsed()
        phase = "wait_response"
        response_by = body_by if autonomous else headers_by
        with _bounded_io(sock, remaining(response_by, response_by - started, stage=phase)):
            response = _getresponse(connection, timing, elapsed)
            resources.callback(response.close)
            delivery = "responded"
            if type(response.status) is int and 100 <= response.status <= 599:
                status = response.status
        phase = "record_response"
        record(phase="response_headers")
        phase = "response_headers"
        guard()
        require(status == 200, "provider_rejected")
        require(response.headers.get_content_type() == "application/json", "invalid_content_type")
        length = response.length
        require(length is None or length <= RESPONSE_LIMIT, "response_too_large")
        phase = "read_response"
        with _bounded_io(sock, remaining(body_by, stage=phase)):
            data = response.read(RESPONSE_LIMIT + 1)
            read_ms = elapsed()
        require(len(data) <= RESPONSE_LIMIT, "response_too_large")
        require(length is None or len(data) == length, "short_read")
        if timing["response_read"] != "incomplete_headers":
            timing["body_ms"] = read_ms
        phase = "close"
        resources.close()
        phase = "parse_response"
        result = decode(data)
        require(type(result) is dict, "invalid_model_response")
        phase = "record_response"
        record(phase="complete", usage=result.get("usage"), outcome="response")
        phase = "complete"
        guard()
        remaining(body_by)
        return sequence, result
    except BaseException as error:
        reason = ("record_error" if phase in ("record_request", "record_response")
                  else fixed_reason(error, "transport_error"))
        if reason == "expired":
            timing.update(timeout_source="authorization", timeout_trigger="deadline")
        elif reason == "timeout" and "timeout_source" not in timing:
            timing["timeout_source"] = limits.get(phase, {}).get("source", "unknown")
            timing["timeout_trigger"] = "timer" if isinstance(error, _WindowTimeout) else "operation"
        try:
            record(phase=phase, outcome="failed", reason=reason)
        except Exception:
            # Preserve the last committed evidence. Never retry the POST or use a second store.
            raise Denied("record_error") from None
        if not isinstance(error, Exception):
            raise
        raise Denied(reason) from None
    finally:
        resources.close()


@contextmanager
def execution(envelope, action, initial, build, version, catalog, roles, prompts, *, supplements=None):
    host, scope = authenticate(envelope)
    root = host.root
    permissions = validate(host, scope, action, fingerprint(initial), version, catalog, supplements=supplements)
    project = current(initial["project"], supplements)
    preview(roles, prompts, permissions, project)
    stopped = Event()

    def guard():
        require(not stopped.is_set() and not (root / "STOP").exists(), "stopped")
        require(time() < scope["expires"], "expired")
        require(trusted_host() == host, "host_changed")
        require(build() == version, "source_changed")

    guard()
    endpoint = urlsplit(scope["endpoint"])
    path = journal_path(host, action)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Obtain the credential only after validating the revision, while admission
    # can still roll back an input change without consuming the waiting state.
    def admit():
        nonlocal key
        guard()
        require("MEDIPLAN_V2_API_KEY" in os.environ, "missing_credentials")
        key = os.environ["MEDIPLAN_V2_API_KEY"]
        require(key and key.isascii() and key.isprintable() and not any(c.isspace() for c in key),
                "invalid_credentials")

    key = None
    journal = Journal(path, pause_file=root / "PAUSE")
    session = journal.begin(scope["job"], scope["decision"], action, scope["revision"],
                            initial, scope["limit"], build=version, supplements=supplements,
                            permissions=permissions, guard=admit, task_limit=scope.get("task_limit"),
                            token_pause=scope.get("token_pause"))

    def complete(role, attempt, messages, tools):
        guard()
        permissions.check(role, ())
        allowed = permissions.tools[role]
        require(all(t["function"]["name"] in allowed for t in tools), "tool_denied")
        raw = body(scope["model"], messages, tools, policy=wires[role])
        guard()
        sequence = reserve_request(session, role, attempt, raw)

        def write(connection):
            connection.request("POST", endpoint.path, raw,
                               {"Authorization": "Bearer " + key, "Content-Type": "application/json"})

        try:
            return _exchange(session, sequence, guard, scope["expires"],
                             lambda seconds: HTTPSConnection(endpoint.hostname, timeout=seconds), write,
                             autonomous=permissions.autonomous)
        except Denied as error:
            stopped.set()
            if permissions.autonomous and session.safe_service_pause(sequence):
                raise PauseRequested("service_unavailable", trigger=dict(
                    reason="service_unavailable", sequence=sequence, role=role, signal=str(error))) from None
            raise
        except BaseException:
            stopped.set()
            raise

    try:
        wires = policies(roles, prompts, permissions, project, reads=session.reads)
        yield session, permissions, guard, complete
    finally:
        stopped.set()
        session.close()
