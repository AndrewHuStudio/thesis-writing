"""The model chooses each action. Only Lead may open scoped child tasks."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from threading import RLock
from uuid import uuid4

from .attempts import fixed_reason
from .data import Denied, decode, encode, fingerprint, require
from .disclosure import HASH, TASK, clean_strings, text_issue
from .engine import LEAD_END, describe, use_tool
from .store import MAX_REQUESTS, Snapshot
from .validation import InvalidArguments, validate_call


@dataclass(frozen=True)
class Feedback:
    role: str
    task_id: str
    issues: list
    rejection: tuple[str, str] | None = None


@dataclass
class ArgumentCorrection:
    pending: Feedback | None = None
    used: bool = False

    def accept(self, failure):
        if failure:
            if self.used:
                raise InvalidArguments(failure.issues, rejection=failure.rejection)
            self.used = True
        self.pending = failure


class DelegationDenied(Denied):
    def __init__(self, reason, field, kind):
        super().__init__(reason)
        self.rejection = (field, kind)


def task_context(goal, view, role, task_id, validation=None):
    context = {"goal": goal, "data": view.data, "versions": view.versions, "task": task_id}
    if validation is not None:
        require(validation.role == role and validation.task_id == task_id, "wrong_feedback_scope")
        context["validation"] = {"error": "invalid_arguments", "issues": validation.issues}
    return context


def first_messages(prompt, context):
    return [{"role": "system", "content": prompt},
            {"role": "user", "content": encode(context).decode()}]


@dataclass(frozen=True)
class Frame:
    role: str
    task_id: str
    objective: str
    turn: Snapshot
    messages: list
    definitions: list
    parent_id: str | None


def prepare_turn(roles, prompts, session, permissions, role_name, objective, task_id,
                 receipts=(), feedback=None, *, parent_id=None):
    permissions.check(role_name, ())
    require(type(task_id) is str and TASK.fullmatch(task_id), "invalid_identifier")
    role = roles[role_name]
    turn = session.snapshot(role.reads, role.writes)
    session.reads.check_scope(role_name, task_id, permissions, versions=turn.versions)
    context = task_context(objective, turn, role_name, task_id, feedback)
    if receipts:
        context["receipts"] = list(receipts)
    definitions = describe(role, permissions.tools, reads=session.reads, context=context)
    return Frame(role_name, task_id, objective, turn, first_messages(prompts[role_name], context),
                 definitions, parent_id)


def delegate_frame(roles, prompts, session, permissions, parent, args):
    """Authorize against the actual parent turn before creating the receiving task."""
    require(parent.role == "Lead" and parent.parent_id is None, "invalid_delegation")
    current = prepare_turn(roles, prompts, session, permissions, parent.role, parent.objective,
                           parent.task_id)
    require(parent.turn == current.turn, "stale_turn")
    require(encode(parent.definitions) == encode(current.definitions), "tool_denied")
    schemas = {d["function"]["name"]: d["function"]["parameters"] for d in current.definitions}
    feedback = validate_action("delegate", args, schemas, permissions, parent.role, parent.task_id)
    if feedback:
        raise InvalidArguments(feedback.issues, rejection=feedback.rejection)
    child = prepare_turn(roles, prompts, session, permissions, args["role"], args["goal"],
                         uuid4().hex, parent_id=parent.task_id)
    require(child.turn.decision == parent.turn.decision and "project" in child.turn.data
            and all(parent.turn.versions.get(k) == v for k, v in child.turn.versions.items())
            and all(parent.turn.data.get(k) == v for k, v in child.turn.data.items()), "stale_turn")
    session.reads.delegate(child, roles[child.role], permissions)
    return child


def check_delegate(args, permissions, role):
    if "role" in args:
        target = args["role"]
        if role != "Lead" or type(target) is not str or target == "Lead":
            raise DelegationDenied("invalid_delegation", "role", "invalid")
        try:
            permissions.check(target, ())
        except Denied as error:
            raise DelegationDenied(str(error), "role", "unauthorized") from None
    # A restricted value must still stop the turn, even if it also misses the enum.
    if type(args.get("goal")) is str:
        kind = text_issue(args["goal"])
        if kind:
            reason = "invalid_delegation" if kind == "blank" else "disclosure_denied"
            raise DelegationDenied(reason, "goal", kind)


def validate_action(name, args, schemas, permissions, role, task_id):
    permissions.check(role, [name])
    require(name in schemas, "tool_denied")
    if name == "delegate" and isinstance(args, dict):
        check_delegate(args, permissions, role)
    try:
        validate_call(schemas[name], args)
    except InvalidArguments as error:
        if name == "delegate":
            first = error.issues[0]
            error.rejection = (first["path"], first["kind"])
        if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
            raise
        return Feedback(role, task_id, error.issues, error.rejection)
    if "candidate_id" in args:
        require(HASH.fullmatch(args["candidate_id"]), "invalid_candidate")
    clean_strings({k: v for k, v in args.items() if k != "candidate_id"})
    return None


def actions(response, definitions, permissions, role, task_id, *, observe):
    choices = response.get("choices")
    require(type(choices) is list and len(choices) == 1, "invalid_model_response")
    choice = choices[0]
    require(type(choice) is dict and type(choice.get("message")) is dict, "invalid_model_response")
    msg = choice["message"]
    require(msg.get("role") == "assistant", "unexpected_role")
    calls = msg.get("tool_calls", [])
    require(type(calls) is list and len(calls) <= 8, "invalid_calls")
    if not calls:
        require(choice.get("finish_reason") == "stop" and type(msg.get("content")) is str
                and msg["content"].strip(), "incomplete_response")
        return msg["content"], [], None
    require(choice.get("finish_reason") == "tool_calls", "incomplete_response")
    require(all(type(call) is dict and type(call.get("function")) is dict
                and type(call["function"].get("name")) is str for call in calls), "invalid_tool_call")
    names = [call["function"]["name"] for call in calls]
    schemas = {row["function"]["name"]: row["function"]["parameters"] for row in definitions}
    observe([name for name in names if name in schemas])
    permissions.check(role, names)
    require(len(names) == 1 or not set(names).intersection(LEAD_END), "mixed_terminal")
    parsed = []
    ids = set()
    for call in calls:
        key, function = call.get("id"), call["function"]
        require(type(key) is str and key and key not in ids and call.get("type") == "function",
                "invalid_tool_call")
        ids.add(key)
        name = function["name"]
        require(name in schemas, "tool_denied")
        require(type(function.get("arguments")) is str, "invalid_tool_call")
        args = decode(function["arguments"])
        parsed.append((name, args))
    diagnostics = [validate_action(name, args, schemas, permissions, role, task_id) for name, args in parsed]
    failure = next((d for d in diagnostics if d), None)
    return None, [] if failure else parsed, failure


def parallel(items, run):
    if len(items) < 2:
        return [run(item) for item in items]
    with ThreadPoolExecutor(max_workers=len(items)) as workers:
        return list(workers.map(run, items))


@contextmanager
def processing(session, sequence):
    try:
        yield
    except Exception as error:
        if not session.status().get("terminal"):
            rejection = error.rejection if isinstance(error, (DelegationDenied, InvalidArguments)) else None
            session.record(sequence, outcome="failed", reason=fixed_reason(error, "execution_failed"),
                           rejection=rejection)
        raise


@contextmanager
def guarded_turn(session, boundary):
    with boundary:
        try:
            yield
        except Exception as error:
            # Seal a fatal failure before another delegated task can send.
            # A smaller admission allowance can be resumed with fresh authority.
            status = session.status()
            allowance = isinstance(error, Denied) and str(error) == "limit_reached"
            if not status.get("terminal") and not allowance:
                session.publish(session.snapshot((), ()), {}, terminal="blocked")
            raise


def collaborate(roles, prompts, goal, session, permissions, guard, complete):
    # A response and its local publications precede the next physical request,
    # including across sibling delegations. Never join child tasks under this lock.
    boundary = RLock()

    def task(role_name, objective, first=None):
        task_id = first.task_id if first else uuid4().hex
        try:
            run_task(role_name, objective, first, task_id)
        finally:
            reference = session.reads.finish(role_name, task_id)
        return reference

    def run_task(role_name, objective, first, task_id):
        permissions.check(role_name, [])
        role = roles[role_name]
        parent_id = first.parent_id if first else None
        receipts, correction = [], ArgumentCorrection()
        turn_number = 0

        def local(item):
            name, args = item
            result = use_tool(session, permissions, role, name, args, frame.turn, task_id, objective,
                              guard, sequence=sequence)
            return {"name": name, "result": result}

        def delegate(child):
            return {"name": "delegate", "result": task(child.role, child.objective, child)}

        def observe(names):
            session.record(sequence, outcome="tool_calls", names=names)

        while True:
            with guarded_turn(session, boundary):
                status = session.status()
                if status.get("terminal"):
                    return
                if status["attempts"] == MAX_REQUESTS:
                    session.publish(session.snapshot((), ()), {}, terminal="limit_reached")
                    return
                session.check_budget()
                guard()
                frame = first or prepare_turn(roles, prompts, session, permissions, role_name,
                                              objective, task_id, receipts, correction.pending, parent_id=parent_id)
                first = None
                turn_number += 1
                attempt = fingerprint([session.decision, task_id, turn_number])
                sequence, response = complete(role_name, attempt, frame.messages, frame.definitions)
                with processing(session, sequence):
                    _, calls, failure = actions(response, frame.definitions, permissions, role_name,
                                                task_id, observe=observe)
                    guard()
                    session.publish(frame.turn, {})
                    correction.accept(failure)
                    if failure:
                        session.record(sequence, outcome="validation", reason="invalid_arguments",
                                       rejection=failure.rejection)
                        continue
                    if not calls:
                        session.record(sequence, outcome="finished")
                        if session.status()["attempts"] == MAX_REQUESTS:
                            session.publish(session.snapshot((), ()), {}, terminal="limit_reached")
                        return
                    children = [delegate_frame(roles, prompts, session, permissions, frame, args)
                                for name, args in calls if name == "delegate"]
                    if children:
                        session.record(sequence, outcome="delegated")
                    receipts = parallel([item for item in calls if item[0] != "delegate"], local)
                    if session.status().get("terminal"):
                        return
            receipts.extend(parallel(children, delegate))

    return task("Lead", goal)
