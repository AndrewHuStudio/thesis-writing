"""Only the working revision lives here. LangGraph checkpoints retain previous revisions."""
from typing import TypedDict

from infrastructure.data import fingerprint

ROLES = ("lead", "analyst", "topology", "layout")
OWNERS = {"evidence": "analyst", "brief": "analyst", "prediction": "topology",
          "topology": "topology", "candidate": "layout", "review": "lead"}
DEPENDENTS = {"brief": ("prediction", "topology", "candidate", "review"),
              "prediction": ("topology", "candidate", "review"),
              "topology": ("candidate", "review"), "candidate": ("review",)}


class Project(TypedDict, total=False):
    commission: str
    site: dict
    requirements: list
    access_rules: list
    journeys: list | None
    mode: str
    role: str
    turn: int
    status: str
    task: str
    issues: list
    awaiting: list
    events: list
    versions: dict
    messages: list
    history: dict
    call: dict
    research_batch: dict
    searches: dict
    evidence: list
    references: list
    decisions: list
    brief: dict
    prediction: dict
    topology: dict
    candidate: dict
    review: dict
    conclusion: str
    paused: str
    progress: int
    recent: list
    last_error: str


def initial(commission, site, requirements, mode, access_rules=None, journeys=None):
    return Project(commission=commission, site=site, requirements=requirements, mode=mode,
                   access_rules=access_rules or [], journeys=journeys,
                   role="analyst" if mode == "solo" else "lead", turn=0, progress=0,
                   status="running", task="请根据原始委托开始工作", issues=[], awaiting=[], events=[],
                   versions={}, messages=[], history={}, searches={}, recent=[], last_error="")


def publish(state, role, artifact):
    """A new upstream revision makes derived results unavailable immediately."""
    update = {}
    versions = state["versions"].copy()
    for key, value in artifact.items():
        if key == "decisions":
            from services.decisions import merge_decision
            merged = merge_decision(state, role, value)
            if merged:
                update.update(merged)
                versions[key] = versions.get(key, 0) + 1
            continue
        if key == "references":
            if value != state.get(key):
                update[key] = value
            continue
        if OWNERS[key] != role:
            raise ValueError("role_cannot_publish")
        if key == "evidence":
            # Each successful local lookup adds sources, even if another discipline takes over.
            value = list({r["id"]: r for r in [*state.get(key, []), *value]}.values())
        if value == state.get(key):
            continue
        update[key] = value
        versions[key] = versions.get(key, 0) + 1
        update.update(dict.fromkeys(DEPENDENTS.get(key, ())))
    if update:
        update["versions"] = versions
        if any(k in update and update[k] is not None for k in ("brief", "topology", "candidate", "review")):
            update["progress"] = state["turn"]
    return update


def record(state, role, action, note, **fields):
    event = dict(turn=state["turn"], role=role, action=action, note=note, **fields)
    return state["events"] + [event]


def identity(state, name, args):
    # Exclude turn counters, prose in handoffs, and monotonically increasing version numbers.
    context = {k: state.get(k) for k in ("brief", "topology", "candidate", "review", "decisions")}
    if name == "transfer":
        args = dict(target=args.get("target"), issue=bool(args.get("issue")),
                    **{field: sorted(map(str, args[field])) if isinstance(args.get(field), (list, dict)) else []
                       for field in ("resolved", "checks", "reopen", "refer", "rulings")})
    return fingerprint([state["role"], name, args, context])
