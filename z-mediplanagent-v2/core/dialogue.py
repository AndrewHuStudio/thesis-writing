"""Direct specialist messages reference shared facts. They never assign work or edit documents."""
from .contracts import PLANNING_GAPS, ROLES
from .data import require
from .validation import validate_call

ROOM_TOPICS = ("adjacency", "door", "window", "separation", "area", "staff_access", "patient_access")
GROUP_TOPICS = ("room_set", "functional_group", "waiting_service", "public_circulation", "building")
CLOSED = ("agree", "escalate")
OPTIONS = ("door", "controlled_door", "wall", "window", "indirect")
BASES = ("access", "journey", "interface", "separation", "area", "entrance", "site", "service")
REPLY_GOALS = {role: f"核对发给 {role} 的待答专业消息并直接答复" for role in ROLES[1:]}


def participants(tools):
    return [role for role in ROLES[1:] if "discuss" in tools.get(role, ())]


def schema(sender, tools):
    targets = [role for role in participants(tools) if role != sender]
    require(sender in participants(tools) and targets, "tool_denied")
    positive = {"type": "integer", "minimum": 1}
    fields = {"to": {"enum": targets}, "topic": {"enum": list(PLANNING_GAPS)},
              "kind": {"enum": ["clarify", "feedback", "propose", "disagree", *CLOSED]},
              "project_version": positive, "reply_to": positive, "basis": {"enum": list(BASES)}}
    result = {"type": "object", "additionalProperties": False, "properties": fields,
              "required": ["to", "kind", "topic", "project_version"]}
    if sender == "Analyst" or not any(role != "Analyst" for role in targets):
        return result
    fields["topic"]["enum"].extend((*ROOM_TOPICS, *GROUP_TOPICS))
    fields["kind"]["enum"].append("counter")
    fields.update(option={"enum": list(OPTIONS)}, brief_version=positive,
                  room_indices={"type": "array", "minItems": 1, "uniqueItems": True,
                                "items": {"type": "integer", "minimum": 0}})
    # A group is a scope for review, never a proposal to connect every pair.
    group = {
        "required": ["basis"],
        "properties": {"kind": {"enum": ["clarify", "feedback", *CLOSED]}, "room_indices": {"minItems": 2}},
        "if": {"properties": {"topic": {"const": "building"}}},
        "then": {"not": {"required": ["room_indices"]}},
        "else": {"required": ["room_indices"]},
    }
    scoped = {
        "required": ["brief_version"],
        "properties": {"to": {"not": {"const": "Analyst"}}},
        "if": {"properties": {"topic": {"enum": list(ROOM_TOPICS)}}},
        "then": {"required": ["room_indices"], "properties": {"room_indices": {"maxItems": 2}}},
        "else": group,
    }
    result["allOf"] = [
        {"if": {"properties": {"kind": {"const": "counter"}}},
         "then": {"required": ["option", "basis", "reply_to"]}},
        {"if": {"required": ["option"]},
         "then": {"required": ["room_indices"], "properties": {
             "kind": {"enum": ["propose", "counter"]}, "room_indices": {"minItems": 2}}}},
        {"if": {"properties": {"topic": {"enum": list(PLANNING_GAPS)}}},
         "then": {"not": {"anyOf": [{"required": ["brief_version"]}, {"required": ["room_indices"]}]}},
         "else": scoped},
    ]
    return result


def _implemented(docs, message, option, *, after=0, direction=0):
    topology = docs.get("topology")
    if not topology or topology[0] <= after or topology[4].get("revision", 0) < direction:
        return False
    if any(k not in docs or docs[k][0] != version for k, version in topology[2].items()):
        return False
    if topology[1]["brief_version"] != message["brief_version"]:
        return False
    rooms = docs["brief"][1]["rooms"]
    pair = {rooms[i]["id"] for i in message["room_indices"]}
    return any({link["a"], link["b"]} == pair and link["kind"] == option
               for link in topology[1]["links"])


def current(steps, docs):
    """Questions follow the documents they reference, not the job's write counter."""
    messages = []
    project = docs.get("project")
    brief = docs.get("brief")
    if brief and not all(key in docs and docs[key][0] == v for key, v in brief[2].items()):
        brief = None
    for step in steps:
        item = step.get("discussion")
        if not item or not project or item["project_version"] != project[0]:
            continue
        require(not {"ruling", "implemented"} & item.keys() and type(item["revision"]) is int
                and item["revision"] > 0 and step["role"] in ROLES[1:],
                "invalid_discussion")
        if "brief_version" in item and (not brief or item["brief_version"] != brief[0]):
            continue
        messages.append(dict(item, sender=step["role"], id=step["sequence"]))
    by_id = {m["id"]: m for m in messages}
    for m in messages:
        prior = by_id.get(m.get("reply_to"))
        if m["kind"] == "agree" and prior and "option" in prior:
            m["implemented"] = _implemented(docs, m, prior["option"])
    for step in steps:
        choice = step.get("ruling")
        if not choice or choice["review_id"] not in by_id:
            continue
        item = by_id[choice["review_id"]]
        proposal = by_id.get(choice["adopt_id"])
        require(step["role"] == "Lead" and proposal and proposal in thread(messages, item)
                and offer(proposal) in OPTIONS, "invalid_arbitration")
        option = offer(proposal)
        item["ruling"] = dict(step=step["sequence"], adopt_id=proposal["id"], option=option,
                              implemented=_implemented(docs, item, option, after=choice["replace_version"],
                                                       direction=choice["revision_version"]))
    return messages


def visible(steps, docs, role, tools):
    peers = participants(tools)
    messages = []
    for item in current(steps, docs):
        sender, target = item["sender"], item["to"]
        if sender not in peers or target not in peers or role not in ("Lead", sender, target):
            continue
        # Revalidate the closed vocabulary under the receiving grant.
        validate_call(schema(sender, tools), {k: v for k, v in item.items()
                                             if k not in ("revision", "sender", "id", "implemented", "ruling")})
        messages.append(item)
    return messages


def pending(messages):
    answered = {m["reply_to"] for m in messages if "reply_to" in m}
    return [m for m in messages if m["id"] not in answered and m["kind"] not in CLOSED and "ruling" not in m]


def answer_schema(sender, tools, messages):
    """Narrow the normal signed vocabulary to the recipient's open questions."""
    inbox = [m for m in pending(messages) if m["to"] == sender]
    require(inbox and sender in participants(tools), "invalid_discussion")
    result = schema(sender, tools)
    result["required"].append("reply_to")
    fields = result["properties"]
    fields["reply_to"] = fields["reply_to"] | {"enum": [m["id"] for m in inbox]}
    fields["to"]["enum"] = sorted({m["sender"] for m in inbox})
    fields["topic"]["enum"] = sorted({m["topic"] for m in inbox})
    return result


def needs_review(messages):
    unanswered = {m["id"] for m in pending(messages)}
    reviews = []
    for message in messages:
        if "ruling" in message:
            if not message["ruling"]["implemented"]:
                reviews.append(message["id"])
        elif message["kind"] == "escalate" or (message["kind"] == "disagree" and message["id"] in unanswered):
            reviews.append(message["id"])
    return reviews


def thread(messages, last):
    """Follow the actual reply chain, never another pair sharing the same topic."""
    by_id = {m["id"]: m for m in messages}
    while True:
        yield last
        if "reply_to" not in last:
            return
        key = last["reply_to"]
        require(key in by_id and key < last["id"], "invalid_discussion")
        last = by_id[key]


def offer(message):
    if "option" in message:
        return message["option"]
    if message["kind"] == "propose" and message["topic"] in OPTIONS:
        return message["topic"]
    return None


def arbitration_options(messages):
    """Lead can refer only to proposals made in this active room dispute."""
    review = set(needs_review(messages))
    return [dict(review_id=m["id"], adopt_id=prior["id"])
            for m in messages if m["id"] in review and "ruling" not in m and len(m.get("room_indices", ())) == 2
            for prior in thread(messages, m) if offer(prior)]


def check_ruling(messages, docs, revision):
    choice = revision["arbitration"]
    require(choice in arbitration_options(messages) and revision["target"] == "Topology"
            and revision["source"] in ("brief", "topology", "layout"), "invalid_arbitration")
    message = next(m for m in messages if m["id"] == choice["review_id"])
    rooms = docs["brief"][1]["rooms"]
    require({rooms[i]["id"] for i in message["room_indices"]} == set(revision["affected"]),
            "invalid_arbitration")
    version = docs["revision"][0] if "revision" in docs else 0
    return dict(**choice, revision_version=version+1, replace_version=revision["replace_version"])


def awaiting_implementation(messages):
    return [m["id"] for m in messages if m.get("implemented") is False]


def blocks_selection(messages):
    return bool(pending(messages) or needs_review(messages) or awaiting_implementation(messages))


def report(steps, docs):
    if not any("discussion" in s for s in steps):
        return {}
    # Local operator view. Show only the bounded vocabulary of the active thread.
    tools = {role: ("discuss",) for role in ROLES[1:]}
    messages = visible(steps, docs, "Lead", tools)
    return {"coordination": dict(messages=messages,
                                 pending=[m["id"] for m in pending(messages)],
                                 decisions=[m["id"] for m in messages if m["kind"] in CLOSED],
                                 awaiting_implementation=awaiting_implementation(messages),
                                 lead_review=needs_review(messages))}


def _members(message):
    indices = message.get("room_indices", ())
    return frozenset(indices) if message["topic"] in GROUP_TOPICS else tuple(indices)


def check_message(args, frame, messages):
    require(frame.role in REPLY_GOALS, "invalid_discussion")
    require(type(args["project_version"]) is int and args["project_version"] == frame.turn.versions["project"],
            "stale_turn")
    if "brief_version" in args:
        brief = frame.turn.data.get("brief")
        require(brief and type(args["brief_version"]) is int
                and args["brief_version"] == frame.turn.versions["brief"], "stale_turn")
        require(all(type(i) is int and 0 <= i < len(brief["rooms"]) for i in args.get("room_indices", ())),
                "invalid_discussion")
    reply = args.get("reply_to")
    if frame.objective == REPLY_GOALS[frame.role]:
        require(reply, "invalid_discussion")
    require(reply or args["kind"] not in (*CLOSED, "disagree", "counter"), "invalid_discussion")
    if reply:
        require(type(reply) is int, "invalid_discussion")
        prior = next((m for m in messages if m["id"] == reply), None)
        require(prior and prior["sender"] == args["to"] and prior["to"] == frame.role
                and prior["kind"] not in CLOSED and "ruling" not in prior and prior["topic"] == args["topic"]
                and _members(prior) == _members(args)
                and not any(m.get("reply_to") == reply for m in messages), "invalid_discussion")
        if prior["kind"] == "disagree":
            require(args["kind"] in ("counter", "escalate") or
                    (args["topic"] not in ROOM_TOPICS and args["kind"] == "propose"), "invalid_discussion")
        if args["kind"] == "counter" or "option" in args:
            require(args["option"] not in {offer(m) for m in thread(messages, prior)}, "repeated_discussion")
            return
    else:
        require(not any({m["sender"], m["to"]} == {frame.role, args["to"]}
                        and m["topic"] == args["topic"]
                        and set(m.get("room_indices", ())) == set(args.get("room_indices", ()))
                        for m in pending(messages)), "repeated_discussion")
    require(not any(m["sender"] == frame.role and m["to"] == args["to"]
                    and m["kind"] == args["kind"] and m["topic"] == args["topic"]
                    and (args["kind"] != "disagree" or m.get("reply_to") == reply)
                    and _members(m) == _members(args) for m in messages),
            "repeated_discussion")
