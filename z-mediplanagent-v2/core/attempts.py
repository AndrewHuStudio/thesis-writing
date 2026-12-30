"""Bounded, local evidence for a physical request. Never retain content or arguments."""

from dataclasses import dataclass
from http.client import HTTPException, IncompleteRead, RemoteDisconnected
from socket import gaierror
from ssl import SSLCertVerificationError, SSLError
from time import time_ns

from .contracts import PLANNING_GAPS, ROLES
from .data import Denied, decode, encode, fingerprint, require
from .engine import CORRECTABLE
from . import diagnostics, monitor

DOCUMENTS = {"project", "draft", "brief", "predictions", "topology", "layout", "selection", "revision"}
PHASES = {"pre_request", "connect", "record_request", "write", "wait_response", "record_response",
          "response_headers", "read_response", "close", "parse_response", "complete"}
OFFSETS = ("connected_ms", "written_ms", "first_byte_ms", "headers_ms", "body_ms")
READ_STATES = {"not_started", "no_bytes", "incomplete_headers", "complete_headers", "unknown"}
LIMIT_SOURCES = {"socket", "authorization", "headers_window", "total_window"}
IO_STAGES = {"connect", "write", "wait_response", "read_response"}
# More specific types first. RemoteDisconnected is also a ConnectionResetError.
TRANSPORT_ERRORS = (
    (gaierror, "dns_error"), (SSLCertVerificationError, "tls_certificate"), (SSLError, "tls_error"),
    (TimeoutError, "timeout"), (RemoteDisconnected, "remote_disconnect"), (IncompleteRead, "short_read"),
    (HTTPException, "http_protocol"), (ConnectionRefusedError, "connection_refused"),
    (ConnectionResetError, "connection_reset"), (ConnectionAbortedError, "connection_aborted"),
    (BrokenPipeError, "broken_pipe"),
)
REASONS = CORRECTABLE | {
    "record_error", "invalid_content_type", *(code for _, code in TRANSPORT_ERRORS),
    "missing_dependency", "invalid_arguments", "tool_denied", "role_denied", "invalid_delegation",
    "parallel_denied", "mixed_terminal", "invalid_calls", "unexpected_role", "invalid_model_response",
    "invalid_tool_call", "incomplete_response", "invalid_json", "duplicate_field", "invalid_number",
    "invalid_candidate", "invalid_result", "invalid_terminal", "invalid_once", "disclosure_denied",
    "stale_input", "stale_turn", "write_refused", "provider_rejected", "response_too_large",
    "stopped", "source_changed", "host_changed", "expired", "transport_error", "tool_failed",
    "execution_failed", "reported_blocked", "candidate_requires_return", "no_eligible_layout",
    "evidence_denied", "evidence_withdrawn", "knowledge_unavailable", "index_changed",
    "discussion_pending", "invalid_arbitration",
    "invalid_gap_receipt", "invalid_evidence", "evidence_unread", "invalid_discussion", "repeated_discussion",
    "model_unavailable", "model_mismatch", "inference_failed", "invalid_prediction",
}
OUTCOMES = {"brief_ready", "topology_ready", "gaps_reported", "reserved", "response", "validation", "tool_calls",
            "delegated", "discussed", "read_only", "published",
            "correction", "returned", "selected", "blocked", "finished", "failed"}
DELIVERY = ("not_sent", "unknown", "responded")
DELEGATE_KINDS = {"required", "enum", "type", "unknown_field", "invalid",
                  "blank", "length", "restricted", "unauthorized"}


def fixed_reason(value, fallback):
    if isinstance(value, Denied):
        value = str(value)
    elif fallback == "transport_error":
        for kind, code in TRANSPORT_ERRORS:
            if isinstance(value, kind):
                return code
    return value if type(value) is str and value in REASONS else fallback


def usage_counts(usage):
    if type(usage) is not dict:
        return None
    counts = {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
              if type(usage.get(key)) is int and 0 <= usage[key] < 2**63}
    return counts or None


def _unique(values):
    return sorted({fingerprint(item) for item in values})


@dataclass(frozen=True)
class RequestScope:
    versions: dict
    effective: str
    role: str
    approved: frozenset
    visible: frozenset
    task: str
    hits: frozenset
    excerpts: frozenset
    request_bytes: int
    planning: dict | None = None
    progress: tuple = ()
    fields: frozenset = frozenset()
    rulings: tuple = ()

    @classmethod
    def projected(cls, role, raw):
        """Use only the final disclosure. UUIDs, order and repetitions are not new facts."""
        request = decode(raw)
        context = decode(request["messages"][1]["content"])
        versions = context["versions"]
        require(versions.keys() <= DOCUMENTS and all(type(v) is int and v >= 0
                for v in versions.values()), "invalid_scope")
        task = context.pop("task")
        records = context.pop("receipts", [])
        # Keep these identifiers in the live session only. The task UUID must
        # still be excluded from the repeated-input comparison.
        hits = frozenset(hit["id"] for rec in records if rec.get("name") == "search_knowledge"
                         for hit in rec.get("hits", ()))
        excerpts = frozenset(rec["evidence"]["id"] for rec in records
                             if rec.get("name") == "read_evidence" and "evidence" in rec)
        planning = next((rec["planning"] for rec in records
                         if rec.get("name") == "plan_demand" and "planning" in rec), None)
        for record in records:
            record.pop("task", None)
            record.pop("revision", None)  # Global counter, not versions.revision.
            if "issues" in record:
                record["issues"] = _unique(record["issues"])
        if "validation" in context:
            validation = context["validation"]
            validation["issues"] = _unique(validation["issues"])
        # The granted tool set and delegate targets are effective inputs. Compare
        # the current set, never the number of iterations or accumulated transcript.
        tools = request.get("tools", [])
        approved = frozenset(t["function"]["name"] for t in tools)
        fields = frozenset(field for tool in tools
                           for field in diagnostics.declared_fields(tool["function"]["parameters"]))
        rulings = tuple(choice for tool in tools if tool["function"]["name"] == "request_revision"
                        for choice in tool["function"]["parameters"]["properties"].get("arbitration", {}).get("enum", ()))
        tools = _unique(tools)
        effective = fingerprint([role, context, _unique(records), tools])
        return cls(versions, effective, role, approved, frozenset(context["data"]), task, hits, excerpts, len(raw),
                   planning, monitor.signature(role, context, records, tools), fields, rulings)


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS pre_send_refusals(job TEXT PRIMARY KEY, role TEXT, reason TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS attempt_steps(
        job TEXT, sequence INTEGER, effective TEXT, summary BLOB, refused_sequence INTEGER,
        PRIMARY KEY(job,sequence), UNIQUE(job,effective))""")


def versions_match(docs, versions):
    return all((docs[k][0] if k in docs else 0) == version for k, version in versions.items())


def admit(db, job, sequence, scope, documents, *, monitored_decision=None):
    docs = decode(documents)
    # A dependency outside the reader's grant can invalidate a visible document
    # without changing its own version. Recheck the stored links under the debit lock.
    require(versions_match(docs, scope.versions) and all(
        key in docs and versions_match(docs, docs[key][2]) for key in scope.visible), "stale_turn")
    effective = scope.effective
    if monitored_decision is not None:
        effective = monitor.before_send(db, job, monitored_decision, sequence, scope, docs)
    repeated = db.execute("SELECT sequence FROM attempt_steps WHERE job=? AND effective=?",
                          (job, effective)).fetchone()
    if repeated:
        db.execute("UPDATE attempt_steps SET refused_sequence=? WHERE job=? AND sequence=?",
                   (sequence, job, repeated[0]))
        return False
    summary = dict(versions=scope.versions, tools=[], outcome="reserved", reason=None,
                   delivery="not_sent", usage=None)
    if monitored_decision is not None:
        # Correlate with service logs even if no response header ever arrives.
        summary.update(request_bytes=scope.request_bytes, reserved_at_ms=time_ns() // 1_000_000)
    db.execute("INSERT INTO attempt_steps VALUES(?,?,?,?,NULL)",
               (job, sequence, effective, encode(summary)))
    return True


def _record_timing(summary, timing, limits):
    require(type(timing) is dict and all(type(k) is str for k in timing)
            and timing.keys() <= {*OFFSETS, "response_read", "timeout_source", "timeout_trigger"}
            and type(timing.get("response_read")) is str and timing["response_read"] in READ_STATES
            and "elapsed_ms" in summary, "invalid_timing")
    last = 0
    for name in OFFSETS:
        if name in timing:
            value = timing[name]
            require(type(value) is int and last <= value <= summary["elapsed_ms"], "invalid_timing")
            last = value
    state = timing["response_read"]
    require(("written_ms" not in timing or ("connected_ms" in timing and summary["delivery"] != "not_sent"))
            and (state == "not_started" or "written_ms" in timing)
            and (("first_byte_ms" in timing) == (state in {"incomplete_headers", "complete_headers"}))
            and (("headers_ms" in timing) == (state == "complete_headers"))
            and ("body_ms" not in timing or state in {"complete_headers", "unknown"})
            and (summary["delivery"] == "responded" or not {"headers_ms", "body_ms"}.intersection(timing)),
            "invalid_timing")
    if "timeout_source" in timing or "timeout_trigger" in timing:
        require(summary["reason"] in {"expired", "timeout"}
                and type(timing.get("timeout_source")) is str
                and timing["timeout_source"] in LIMIT_SOURCES | {"unknown"}
                and type(timing.get("timeout_trigger")) is str
                and timing["timeout_trigger"] in {"deadline", "timer", "operation"}, "invalid_timing")
    require(type(limits) is dict and all(type(k) is str for k in limits)
            and limits.keys() <= IO_STAGES, "invalid_limits")
    for item in limits.values():
        require(type(item) is dict and all(type(k) is str for k in item) and item.keys() == {"ms", "source"}
                and type(item["ms"]) is int and 0 <= item["ms"] < 2**63
                and type(item["source"]) is str and item["source"] in LIMIT_SOURCES, "invalid_limits")
    # A later failure may extend the observations, never rewrite earlier milestones.
    require(summary.get("timing", {}).items() <= timing.items()
            and summary.get("limits", {}).items() <= limits.items(), "invalid_timing")
    summary.update(timing=timing, limits=limits)


def update(db, job, sequence, scope, *, delivery=None, usage=None, outcome=None, reason=None, hint=None,
           names=(), executed=None, phase=None, elapsed_ms=None, http_status=None, rejection=None,
           timing=None, limits=None, gaps=None, discussion=None, issues=(), ruling=None, confirmed_gap=None):
    require(scope is not None, "invalid_attempt")
    row = db.execute("SELECT summary FROM attempt_steps WHERE job=? AND sequence=?",
                     (job, sequence)).fetchone()
    require(row is not None, "invalid_attempt")
    summary = decode(row[0])
    if ruling is not None:
        require(scope.role == "Lead" and executed == ("Lead", "request_revision") and outcome == "published"
                and set(ruling) == {"review_id", "adopt_id", "revision_version", "replace_version"}
                and all(type(n) is int for n in ruling.values())
                and dict(review_id=ruling["review_id"], adopt_id=ruling["adopt_id"]) in scope.rulings
                and ruling["revision_version"] == scope.versions["revision"] + 1
                and ruling["replace_version"] == scope.versions["topology"], "invalid_arbitration")
        summary["ruling"] = ruling
    if discussion is not None:
        require(summary["tools"] == ["discuss"] and summary["outcome"] == "tool_calls"
                and outcome == "discussed", "invalid_discussion")
        summary["discussion"] = discussion
    if confirmed_gap is not None:
        require(scope.role == "Lead" and summary["tools"] == ["wait_for_supplement"]
                and summary["outcome"] == "tool_calls" and outcome == "gaps_reported"
                and type(confirmed_gap) is int and 0 < confirmed_gap < sequence, "invalid_gap_receipt")
        summary["confirmed_gap"] = confirmed_gap
    if gaps is not None:
        require(scope.role == "Analyst" and summary["tools"] == ["report_planning_gaps"]
                and type(gaps) is list and gaps and all(k in PLANNING_GAPS for k in gaps)
                and len(set(gaps)) == len(gaps), "invalid_scope")
        summary["gaps"] = gaps
    if delivery is not None:
        require(delivery in DELIVERY and DELIVERY.index(delivery) >= DELIVERY.index(summary["delivery"]),
                "invalid_delivery")
        summary["delivery"] = delivery
    if phase is not None:
        require(type(phase) is str and phase in PHASES, "invalid_phase")
        summary["phase"] = phase
    if elapsed_ms is not None:
        require(type(elapsed_ms) is int and summary.get("elapsed_ms", 0) <= elapsed_ms < 2**63,
                "invalid_elapsed")
        summary["elapsed_ms"] = elapsed_ms
    if http_status is not None:
        require(type(http_status) is int and 100 <= http_status <= 599
                and summary["delivery"] == "responded"
                and summary.get("http_status", http_status) == http_status, "invalid_http_status")
        summary["http_status"] = http_status
    if usage is not None:
        summary["usage"] = usage_counts(usage)
    if names:
        require(len(names) <= 8 and all(type(n) is str and n in scope.approved for n in names),
                "tool_denied")
        summary["tools"] = list(names)
    if executed is not None:
        role, name = executed
        require(role == scope.role and name in scope.approved, "tool_denied")
        if name not in summary["tools"]:
            require(len(summary["tools"]) < 8, "invalid_calls")
            summary["tools"].append(name)
    if outcome is not None:
        require(outcome in OUTCOMES, "invalid_outcome")
        # Parallel successful reads cannot erase a sibling's correction or publication.
        if not (outcome == "read_only" and summary["outcome"] in {"delegated", "published", "correction"}
                or outcome == "published" and summary["outcome"] == "correction"):
            summary["outcome"] = outcome
    if reason is not None:
        summary["reason"] = fixed_reason(reason, "execution_failed")
    if timing is not None or limits is not None:
        _record_timing(summary, timing, limits)
    if rejection is not None:
        require(scope.role == "Lead" and "delegate" in summary["tools"]
                and outcome in ("failed", "validation") and type(rejection) is tuple and len(rejection) == 2
                and all(type(x) is str for x in rejection) and rejection[0] in ("$", "role", "goal")
                and rejection[1] in DELEGATE_KINDS, "invalid_rejection")
        summary["rejection"] = dict(field=rejection[0], kind=rejection[1])
    if reason is not None and outcome in ("failed", "validation", "correction") and phase is None:
        fault = diagnostics.tool_fault(summary["reason"], outcome, scope.fields, hint or rejection, issues)
        if fault:
            summary["diagnostic"] = fault
    db.execute("UPDATE attempt_steps SET summary=? WHERE job=? AND sequence=?",
               (encode(summary), job, sequence))


def terminal_details(db, job):
    # Journals sealed before this feature have no steps. Their evidence stays byte-compatible.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempt_steps'").fetchone():
        return {}, []
    details = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pre_send_refusals'").fetchone():
        refusal = db.execute("SELECT role,reason FROM pre_send_refusals WHERE job=?", (job,)).fetchone()
        if refusal:
            role, reason = refusal
            fault = diagnostics.before_request(reason)
            require(role in ROLES and fault, "invalid_diagnostic")
            details["stop"] = dict(role=role, reason=reason, diagnostic=fault)
    rows = db.execute("""SELECT s.sequence,d.role,s.summary,s.refused_sequence,s.effective FROM attempt_steps s
                         JOIN debits d ON d.job=s.job AND d.sequence=s.sequence
                         WHERE s.job=? ORDER BY s.sequence""", (job,)).fetchall()
    if not rows:
        return details, []
    steps = []
    details["steps"] = steps
    signatures = []
    for sequence, role, summary, refused, effective in rows:
        signatures.append(effective)
        steps.append(dict(sequence=sequence, role=role, **decode(summary)))
        if refused is not None:
            details["stop"] = dict(reason="no_progress", role=role, same_as=sequence,
                                   refused_sequence=refused)
    return details, signatures
