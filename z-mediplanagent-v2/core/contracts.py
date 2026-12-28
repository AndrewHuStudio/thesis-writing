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
"""

from collections.abc import Callable
from dataclasses import dataclass, field

ROLES = ("Lead", "Analyst", "Topology", "Layout")


@dataclass(frozen=True)
class Work:
    role: str
    task_id: str
    goal: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    data: dict
    versions: dict[str, int]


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


@dataclass(frozen=True)
class Delegation:
    """An exact child objective and the tools needed to offer it."""
    role: str
    goal: str
    tools: tuple[str, ...]


@dataclass(frozen=True)
class Role:
    name: str
    prompt: str
    tools: tuple[Tool, ...]
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    delegations: tuple[Delegation, ...] = ()
