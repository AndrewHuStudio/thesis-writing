"""Only a pinned publisher can authorize a specific build, scope and service."""

from dataclasses import dataclass
import re
from time import time

from .contracts import ROLES
from .data import Denied, encode, require
from .dialogue import participants
from .host import trusted_host
from .budget import validate_limits
from .supplements import validate_history

GAP_STAGES = ("gaps", "wait_for_user")
GAP_TOOLS = {"Lead": ("delegate",),
             "Analyst": ("read_commission", "search_knowledge", "read_evidence", "report_planning_gaps")}

# Every design turn already receives the approved project and current revision.
# Only named tools enter a new design preview. Older grants remain unchanged.
DESIGN_TOOLS = {
    "Lead": ("delegate", "request_revision", "inspect_candidate",
             "select_candidate", "return_for_revision", "report_blocked"),
    "Analyst": ("report_planning_gaps", "audit_program",
                "journey_stations", "publish_brief", "discuss"),
    "Topology": ("prediction_dictionary", "predict_access",
                 "read_predictions", "compare_organizations", "publish_topology", "discuss"),
    "Layout": ("solve_layout", "discuss"),
}


def authenticate(envelope):
    require(envelope is not None, "authorization_required")
    host = trusted_host()
    require(type(envelope) is dict and set(envelope) == {"scope", "signature"}, "invalid_authorization")
    require(type(envelope["signature"]) is str and re.fullmatch("[a-fA-F0-9]{128}", envelope["signature"])
            and type(envelope["scope"]) is dict, "invalid_authorization")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(host.publisher)
        key.verify(bytes.fromhex(envelope["signature"]), encode(envelope["scope"]))
    except (InvalidSignature, TypeError, ValueError) as error:
        raise Denied("invalid_authorization") from error
    return host, envelope["scope"]


@dataclass(frozen=True)
class Permissions:
    tools: dict[str, tuple[str, ...]]
    parallel: bool
    diagnostic_scope: str = "local"
    evidence: tuple[str, ...] = ()
    stop_after: str = ""
    repair: bool = False
    expires: int | None = None
    supplements: str | None = None
    autonomous: bool = False
    project_view: str | None = None
    service_trials: bool = False

    @property
    def gap_stage(self):
        return self.stop_after in GAP_STAGES

    def check(self, role, names):
        require(role in self.tools, "role_denied")
        require(self.parallel or len(names) <= 1, "parallel_denied")
        require(all(name in self.tools[role] for name in names), "tool_denied")


def validate(host, scope, action, project, build, catalog, *, supplements=None):
    fields = {"job", "decision", "action", "revision", "project", "build", "subject", "disclosure",
              "endpoint", "model", "expires", "limit", "tools", "parallel"}
    require(type(scope) is dict and fields <= scope.keys() <= fields | {
        "evidence", "stop_after", "repair", "supplements", "task_limit", "token_pause", "autonomous",
        "project_view", "service_trials"}, "invalid_scope")
    if supplements is None:
        require("supplements" not in scope, "wrong_supplements")
    else:
        require(action == "resume" and scope.get("supplements") == validate_history(supplements),
                "wrong_supplements")
    require(all(type(scope[k]) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", scope[k])
                for k in ("job", "decision")), "invalid_identifier")
    require(scope["action"] == action and action in ("run", "resume")
            and scope["build"] == build and scope["project"] == project
            and type(scope["revision"]) is int and scope["revision"] >= 0
            and (action == "run") == (scope["revision"] == 0), "wrong_scope")
    require(scope["subject"] == host.subject, "wrong_scope")
    require(scope["disclosure"] in
            ("role_context_and_tools", "role_context_tools_same_role_validation"),
            "disclosure_denied")
    require((scope["endpoint"], scope["model"]) == (host.endpoint, host.model),
            "wrong_service")
    require(type(scope["expires"]) is int and time() < scope["expires"], "expired")
    validate_limits(scope["limit"], scope.get("task_limit"), scope.get("token_pause"),
                    autonomous=scope.get("autonomous", False))
    return _permissions(scope, catalog)


def wait_review(evidence, catalog, *, planning=False):
    """Unsigned fields for local inspection only. Never supply a job, budget or service authority."""
    scope = dict(stop_after="wait_for_user", disclosure="role_context_and_tools", parallel=False,
                 tools={role: list(tools) for role, tools in GAP_TOOLS.items()}, evidence=evidence)
    if planning:
        scope["tools"]["Analyst"].append("plan_demand")
    return scope, _permissions(scope, catalog)


def _design_tools(project_view, catalog):
    tools = {role: list(names) for role, names in DESIGN_TOOLS.items()}
    for role, name in (("Layout", "trial_layout"), ("Topology", "publish_design_organization")):
        if name in catalog[role]:
            tools[role].append(name)
    if project_view is not None:
        tools["Analyst"].append("plan_demand")
        tools["Lead"].append("wait_for_supplement")
    return tools


def design_review(catalog, *, project_view=None, service_trials=False):
    """Unsigned design profile. Keep the two-role wait grant independent."""
    scope = dict(disclosure="role_context_tools_same_role_validation", parallel=False, repair=True,
                 tools=_design_tools(project_view, catalog), evidence=[])
    if project_view is not None:
        scope["project_view"] = project_view
    if service_trials:
        scope["service_trials"] = service_trials
    return scope, _permissions(scope, catalog)


def _permissions(scope, catalog):
    """Tool and stage constraints only. Authentication and task binding precede this check."""
    allowed = scope["tools"]
    autonomous = scope.get("autonomous", False)
    require(type(autonomous) is bool and not (autonomous and scope["parallel"]), "invalid_scope")
    require(type(scope["parallel"]) is bool and type(allowed) is dict
            and "Lead" in allowed and allowed.keys() <= set(ROLES), "invalid_permissions")
    for role, tools in allowed.items():
        require(type(tools) is list and all(type(name) is str and (
                name in catalog[role] or (name == "discuss" and role != "Lead")
                or (name == "wait_for_supplement" and role == "Lead" and "project_view" in scope))
                for name in tools)
                and len(set(tools)) == len(tools), "invalid_permissions")
    peers = participants(allowed)
    if peers:
        require(len(peers) >= 2 and not scope["parallel"] and "delegate" in allowed["Lead"]
                and all(len(allowed[name]) > 1 for name in peers), "invalid_permissions")
    evidence = scope.get("evidence", [])
    require(type(evidence) is list and len(evidence) <= 64
            and all(type(k) is str and re.fullmatch("[a-p]{64}", k) for k in evidence)
            and len(set(evidence)) == len(evidence), "invalid_scope")
    sources = {"search_knowledge", "read_evidence"} & set(allowed.get("Analyst", ()))
    require(not sources or evidence, "evidence_required")
    stop = scope.get("stop_after", "")
    repair = scope.get("repair", False)
    require(stop in ("", "brief", "topology", *GAP_STAGES) and type(repair) is bool
            and (not repair or ("request_revision" in allowed["Lead"] and "Layout" in allowed))
            and (not (repair or stop or evidence) or not scope["parallel"]), "invalid_scope")
    if stop in GAP_STAGES:
        analyst = set(allowed.get("Analyst", ()))
        if stop == "wait_for_user":
            analyst.discard("plan_demand")
        require(allowed.keys() == GAP_TOOLS.keys() and evidence and allowed["Lead"] == ["delegate"]
                and analyst == set(GAP_TOOLS["Analyst"]),
                "invalid_permissions")
    elif stop:
        owner = "Analyst" if stop == "brief" else "Topology"
        publishers = {"publish_brief"} if stop == "brief" else {"publish_topology", "publish_design_organization"}
        require("delegate" in allowed["Lead"] and publishers.intersection(allowed.get(owner, ()))
                and "Layout" not in allowed
                and (stop != "brief" or "Topology" not in allowed), "invalid_permissions")
    view = scope.get("project_view")
    if "service_trials" in scope:
        require(scope["service_trials"] is True and view is not None, "invalid_scope")
    if "project_view" in scope:
        require(type(view) is str and re.fullmatch("[a-f0-9]{64}", view)
                and not (stop or evidence or scope["parallel"]) and repair
                and scope["disclosure"] == "role_context_tools_same_role_validation"
                and allowed == _design_tools(view, catalog), "invalid_scope")
    return Permissions({k: tuple(v) for k, v in allowed.items()}, scope["parallel"], scope["disclosure"],
                       tuple(evidence), stop, repair, scope.get("expires"), scope.get("supplements"), autonomous, view,
                       service_trials=scope.get("service_trials", False))
