"""Public V2 contract. agents.build_roles() returns dict[str, Role].

Role("Analyst", "analyst.md", (tool,), ("project", "brief"), ("brief",))
Tool("analyze", description, schema, run, inputs=("project",), history=("revision",))
run(args: dict, work: Work) -> Result reads work.data["project"]["commission"]
and work.data["project"]["layout_site"]. Use work.versions.get("brief", 0).
Return Result(output=report, publish={"brief": brief}) on success, or
Result(output=details, error="invalid_input") on rejection. Never write storage.
Role.prompt is a relative UTF-8 filename under prompts/. Core supplies delegate
to Lead. Core owns versions, snapshots, permission checks and atomic publication.
Tool.inputs lists active dependencies. Tool.history lists evidence checked at commit
and recorded for provenance only. Both must be subsets of Role.reads. Only these
keys are visible to run, plus version numbers for authorized output keys.
Tool.once_per_version opts a parameterless read into hiding after success while
its declared inputs and history are still visible at those versions in this task.
Tool.offer_when_ready hides a call until every active input is visible in this turn.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

ROLES = ("Lead", "Analyst", "Topology", "Layout")
PLANNING_GAPS = ("daily", "first_peak", "other_peak", "hours", "service_rate",
                 "department_share", "floor_scope", "room_basis", "journey", "conflicting_evidence")


@dataclass(frozen=True)
class Work:
    role: str
    task_id: str
    goal: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    data: dict
    versions: dict[str, int]
    evidence: tuple[str, ...] = ()
    consulted: frozenset[str] = frozenset()
    repair: bool = False
    autonomous: bool = False


@dataclass(frozen=True)
class Result:
    output: dict
    publish: dict = field(default_factory=dict)
    error: str | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    run: Callable[[dict, Work], Result]
    inputs: tuple[str, ...] = ()
    history: tuple[str, ...] = ()
    once_per_version: tuple[str, ...] = ()
    offer_when_ready: bool = False
    required_goal: str | None = None


@dataclass(frozen=True)
class Delegation:
    """Tools authorize the whole task. Inputs are needed only to start it."""
    role: str
    goal: str
    tools: tuple[str, ...]
    inputs: tuple[str, ...] = ("project",)


@dataclass(frozen=True)
class TurnOptions:
    """Read-only facts for narrowing this turn's already authorized tools."""
    available: frozenset[str]
    evidence: frozenset[str]
    hits: frozenset[str]
    consulted: frozenset[str]
    last_tool: str | None
    last_output: dict


@dataclass(frozen=True)
class Role:
    name: str
    prompt: str
    tools: tuple[Tool, ...]
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    delegations: tuple[Delegation, ...] = ()
    stage_rules: dict[str, Callable[[TurnOptions], dict]] = field(default_factory=dict)
