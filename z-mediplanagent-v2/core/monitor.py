"""Local convergence checks for signed, serial runs. No prompts or arguments in the journal."""
from collections import Counter

from shared.commission_review import uncovered_uses
from shared.journeys import room_uses
from .budget import PauseRequested
from .data import decode, encode, fingerprint, require

BREAKS = {"design_cycle", "no_progress", "handoff_loop", "usage_anomaly", "service_unavailable",
          "unresolved_feedback", "repeated_discussion"}
PAUSES = BREAKS | {"user_pause", "token_pause", "usage_unknown", "admission_limit", "authorization_expired"}


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS monitored_jobs(job TEXT PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS progress_steps(
        job TEXT, sequence INTEGER, state TEXT, objective TEXT, result TEXT, advanced BLOB,
        PRIMARY KEY(job, sequence), UNIQUE(job, state))""")
    db.execute("CREATE INDEX IF NOT EXISTS progress_results ON progress_steps(job,result)")
    db.execute("""CREATE TABLE IF NOT EXISTS interruptions(
        job TEXT, decision TEXT PRIMARY KEY, attempts INTEGER, trigger BLOB)""")


def bind(db, job, action, autonomous):
    if action == "run" and autonomous:
        db.execute("INSERT INTO monitored_jobs VALUES(?)", (job,))
    elif action == "resume":
        enabled = db.execute("SELECT 1 FROM monitored_jobs WHERE job=?", (job,)).fetchone()
        require(bool(enabled) == autonomous, "resume_scope_changed")


def _facts(value):
    """Compare decisions without version counters or explanations. Keep ordered paths intact."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [_facts(item) for item in value]
    if not isinstance(value, dict):
        return value
    fields = {}
    for key, item in value.items():
        if key in {"versions", "task_id", "brief_digest", "rationale", "reason", "strategy", "audit",
                   "candidate_id"}:
            continue
        if key in {"project_version", "brief_version", "draft_version", "topology_version",
                   "predictions_version", "layout_version", "source_version", "replace_version"}:
            continue
        if key == "published":
            fields[key] = sorted(item)
        elif key in {"links", "reviews", "entrances", "actors", "access", "affected"} and isinstance(item, list):
            fields[key] = sorted(_facts(item), key=encode)
        else:
            fields[key] = _facts(item)
    return fields


def signature(role, context, records, tools):
    # The project includes the complete approved supplement history. It never
    # loses identity even when the visible room schedule stays the same.
    objective = fingerprint([role, context["goal"], context["data"]["project"]])
    documents = {k: _facts(v) for k, v in context["data"].items() if k != "project"}
    for key in ("planning", "prior_trials"):
        if key in context:
            documents[key] = _facts(context[key])
    discussion = [{k: v for k, v in message.items() if k not in {"id", "reply_to", "revision"}}
                  for message in context.get("discussion", [])]
    feedback = set()
    for record in records:
        inspected = record.get("summary", {}).get("candidate_id") if record.get("name") == "inspect_candidate" else None
        feedback.add(fingerprint([_facts(record), inspected]))
    state = fingerprint([objective, documents, sorted(feedback), _facts(discussion), tools,
                         context.get("validation"), context.get("recovery")])
    handoff = (role != "Lead" and not records and "validation" not in context) or any(
        r.get("name") == "delegate" and not r.get("published") for r in records)
    return state, objective, handoff, context.get("recovery")


def _interrupt(reason, role, sequence, **details):
    raise PauseRequested(reason, trigger=dict(reason=reason, role=role, sequence=sequence, **details))


def _check_consumption(db, job, decision, sequence):
    # No fixed token ceiling. Check only this admission's last settled response.
    prior = db.execute("""SELECT d.role,s.summary FROM debits d JOIN attempt_steps s USING(job,sequence)
        WHERE d.job=? AND d.decision=? AND d.sequence=?""", (job, decision, sequence)).fetchone()
    if not prior:
        return
    role, raw = prior
    step = decode(raw)
    usage = step.get("usage") or {}
    require(step["delivery"] != "unknown", "delivery_unknown")
    if step["delivery"] == "responded" and not usage.get("total_tokens"):
        _interrupt("usage_anomaly", role, sequence, signal="unreported_usage")
    if {"prompt_tokens", "completion_tokens", "total_tokens"} <= usage.keys():
        if usage["prompt_tokens"] + usage["completion_tokens"] != usage["total_tokens"]:
            _interrupt("usage_anomaly", role, sequence, signal="inconsistent_usage")


def _costlier_failure(db, job, current, previous):
    # Compare the two responses leading into the repeated state. Growth alone
    # is not a fault: both responses must fail the same operation in the same way.
    rows = db.execute("""SELECT d.role,s.summary FROM attempt_steps s JOIN debits d USING(job,sequence)
        WHERE s.job=? AND s.sequence IN (?,?) ORDER BY s.sequence""", (job, previous-1, current-1)).fetchall()
    if len(rows) != 2 or rows[0][0] != rows[1][0]:
        return False
    old, new = (decode(row[1]) for row in rows)
    before, after = ((step.get("usage") or {}).get("total_tokens") for step in (old, new))
    return (new["outcome"] in ("correction", "validation") and before and after and after > before
            and all(old[key] == new[key] for key in ("outcome", "tools", "reason")))


def service_interrupted(step):
    return (step["outcome"] == "failed" and step.get("phase") == "connect"
            and step["delivery"] == "not_sent" and step["reason"] in {
                "dns_error", "connection_refused", "connection_reset", "timeout", "connection_aborted"})


def _outstanding(documents):
    """Use full local deltas, including issues beyond the bounded provider projection."""
    pending = {}
    for name, value in documents.items():
        if not isinstance(value, dict):
            continue
        audit = value.get("audit", {})
        issues = audit.get("issues") or value.get("conflicts")
        if issues:
            pending[name] = sorted(_facts(issues), key=encode)
    return pending


def _check_feedback(db, job, sequence, objective, scope, docs):
    # Only the publisher's own next turn may be stopped by this comparison.
    # A different role must still receive the conflict and decide how to respond.
    prior = db.execute("""SELECT MIN(first.sequence) FROM progress_steps current
        JOIN progress_steps first ON first.job=current.job AND first.result=current.result
        AND first.objective=current.objective AND first.sequence<current.sequence
        WHERE current.job=? AND current.sequence=? AND current.objective=? AND current.advanced IS NULL""",
                       (job, sequence-1, objective)).fetchone()[0]
    if prior is None:
        return
    pending = _outstanding({name: docs[name][1] for name in scope.visible})
    if pending:
        _interrupt("unresolved_feedback", scope.role, sequence, same_as=prior,
                   remaining=sum(map(len, pending.values())), versions=scope.versions)


def before_send(db, job, decision, sequence, scope, docs):
    """Compare the admitted projection inside the debit transaction."""
    _check_consumption(db, job, decision, sequence - 1)
    state, objective, handoff, recovery = scope.progress
    effective = scope.effective
    if "layout" in scope.visible:
        # Candidate IDs also encode upstream versions. Compare the verified geometry instead.
        candidates = docs["layout"][1]["candidates"]
        state = fingerprint([state, sorted(c["receipt"]["geometry_digest"] for c in candidates)])
    if recovery == "service_unavailable":
        prior = db.execute("""SELECT d.decision,s.summary FROM debits d JOIN attempt_steps s USING(job,sequence)
            WHERE d.job=? AND d.sequence=?""", (job, sequence-1)).fetchone()
        require(prior and prior[0] != decision and service_interrupted(decode(prior[1])), "unsafe_retry")
        # A connection that provably never sent anything has no model action
        # to repeat. Preserve every failed debit and require a new signature.
        state = fingerprint([state, decision])
        effective = fingerprint([effective, decision])
    match = db.execute("""SELECT p.sequence,s.effective FROM progress_steps p
        JOIN attempt_steps s USING(job,sequence) WHERE p.job=? AND p.state=?""", (job, state)).fetchone()
    if match:
        if _costlier_failure(db, job, sequence, match[0]):
            _interrupt("usage_anomaly", scope.role, sequence, same_as=match[0],
                       signal="costlier_same_failure", versions=scope.versions)
        reason = "no_progress" if match[1] == scope.effective else "design_cycle"
        if handoff:
            reason = "handoff_loop"
        _interrupt(reason, scope.role, sequence, same_as=match[0], versions=scope.versions)
    if not recovery:
        _check_feedback(db, job, sequence, objective, scope, docs)
    db.execute("INSERT INTO progress_steps(job,sequence,state,objective) VALUES(?,?,?,?)",
               (job, sequence, state, objective))
    return effective


def _room_coverage(draft):
    """Count actual rooms against the commission, independent of proposed scope and room IDs."""
    requirements = draft["audit"]["requirements"]
    hard = requirements["hard"]
    rooms = draft["rooms"]
    uses = room_uses(hard, rooms)
    counts = Counter()
    for room in rooms:
        for name in uses[room["id"]]:
            counts[None, name] += 1
            counts[room["department"], name] += 1
    # A named use without an explicit quantity earns credit only once.
    missing = {(row["source"], row["name"])
               for _, row in uncovered_uses(requirements, draft | {"assumptions": []})}
    return [0 if (item.get("source"), item["name"]) in missing else
            min(item.get("count", 1), counts[item.get("department"), item["name"]])
            for item in hard if item["kind"] == "function"]


def publication(db, job, sequence, changes, links, docs):
    # Count a publication once for the same underlying inputs, even after a rollback in design.
    parents = {name: _facts(docs[name][1]) for name in links}
    issues = _outstanding(changes)
    if issues:
        # Preserve new upstream directions and independently verified evidence.
        # Editing explanations alone cannot retire the same outstanding issues.
        revision = docs.get("revision")
        sources = {name: sorted(value.get("audit", {}).get("evidence", {})) for name, value in changes.items()}
        facts = [parents, issues, sources, _facts(revision[1]) if revision else None]
        if "draft" in issues:
            facts.append(_room_coverage(changes["draft"]))
        result = fingerprint(facts)
    else:
        result = fingerprint([parents, _facts(changes)])
    seen = db.execute("SELECT 1 FROM progress_steps WHERE job=? AND result=?", (job, result)).fetchone()
    advanced = None if seen else encode(sorted(changes))
    db.execute("UPDATE progress_steps SET result=?,advanced=? WHERE job=? AND sequence=?",
               (result, advanced, job, sequence))


def record_break(db, job, decision, attempts, trigger):
    require(trigger["reason"] in BREAKS, "invalid_pause")
    db.execute("INSERT INTO interruptions VALUES(?,?,?,?)", (job, decision, attempts, encode(trigger)))


def _last_progress(progress, steps):
    # A confirmed reply or an evidence read can advance a pending decision
    # before any document is ready to publish.
    for step in reversed(steps):
        if progress and step["sequence"] <= progress[0]:
            return dict(sequence=progress[0], role=progress[1], documents=decode(progress[2]))
        if step["outcome"] in ("gaps_reported", "discussed") or (
                step["outcome"] == "read_only" and step["tools"] in (["read_evidence"], ["inspect_candidate"])):
            return dict(sequence=step["sequence"], role=step["role"], tools=step["tools"])
    return None


def _roles(progress, steps):
    by_role = {}
    for step in steps:
        by_role.setdefault(step["role"], []).append(step)
    report = {}
    for role, rows in by_role.items():
        readings = [s.get("usage") or {} for s in rows]
        latest = next((p for p in progress if p[1] == role), None)
        report[role] = dict(attempts=len(rows), sequence=rows[-1]["sequence"], outcome=rows[-1]["outcome"],
                            last_progress=_last_progress(latest, rows),
                            total_tokens=sum(r.get("total_tokens", 0) for r in readings),
                            unreported=sum("total_tokens" not in r for r in readings),
                            elapsed_ms=sum(s.get("elapsed_ms", 0) for s in rows))
    return report


def report(db, job, steps, state, terminal, active):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitored_jobs'").fetchone():
        return {}
    if not db.execute("SELECT 1 FROM monitored_jobs WHERE job=?", (job,)).fetchone():
        return {}
    progress = db.execute("""SELECT p.sequence,d.role,p.advanced FROM progress_steps p
        JOIN debits d USING(job,sequence) WHERE p.job=? AND p.advanced IS NOT NULL
        ORDER BY p.sequence DESC""", (job,)).fetchall()
    last = steps[-1] if steps else {}
    roles = _roles(progress, steps)
    status = terminal or state.get("state") or ("running" if active else "idle")
    result = dict(status=status, sequence=last.get("sequence", 0), role=last.get("role"),
                  delivery=last.get("delivery"), last_progress=_last_progress(progress[0] if progress else None, steps),
                  roles=roles, total_tokens=sum(r["total_tokens"] for r in roles.values()),
                  unreported=sum(r["unreported"] for r in roles.values()),
                  elapsed_ms=sum(r["elapsed_ms"] for r in roles.values()))
    if last:
        first, = db.execute("""SELECT MIN(sequence) FROM progress_steps WHERE job=? AND objective=(
            SELECT objective FROM progress_steps WHERE job=? AND sequence=?)""",
                            (job, job, last["sequence"])).fetchone()
        result.update(objective_first_seen=first, versions=last["versions"], outcome=last["outcome"],
                      tools=last["tools"])
    history = db.execute("SELECT attempts,trigger FROM interruptions WHERE job=? ORDER BY rowid", (job,))
    result["interruptions"] = [dict(attempts=n, **decode(raw)) for n, raw in history]
    if state.get("pause") in BREAKS:
        result["trigger"] = result["interruptions"][-1]
    if terminal == "blocked":
        result["failure"] = "delivery_unknown" if last.get("delivery") == "unknown" else last.get("reason")
        if "stop" in state:
            result.update(failure=state["stop"]["reason"], failed_role=state["stop"]["role"],
                          diagnostic=state["stop"]["diagnostic"])
        elif last.get("diagnostic"):
            result["diagnostic"] = last["diagnostic"]
    return {"monitor": result}
