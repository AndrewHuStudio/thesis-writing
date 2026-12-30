"""Layout submits the organization and shares only verified candidate summaries."""
from core.contracts import Result, Role
from shared import geometry
from core.schema import TEXT, VERSION, checked, record
from .._commission import commission
from .placements import PLACEMENTS, contacts, issue, resolve
from .solver import solve


def _may_return_conflict(work):
    if not work.repair:
        return False
    last = work.versions.get("layout", 0)
    if not last:
        return True
    # Only a formal return of the latest layout followed by an upstream
    # republication can start another feedback round.
    revision = work.data.get("revision")
    return bool(work.autonomous and revision and (revision.get("conflict") or revision.get("unresolved"))
                and revision["source"] == "layout" and revision["source_version"] == last
                and revision["target_key"] in ("brief", "topology")
                and work.versions[revision["target_key"]] > revision["replace_version"])


def _solve(args, work, method, *, trial=False):
    problem = geometry.inputs(work, args["brief_version"], args["topology_version"])
    if problem.error:
        return problem
    placements = args.get("placements", ())
    decisions = resolve(problem.output, placements) if placements else ()
    if isinstance(decisions, Result):
        return decisions
    result = solve(problem.output, method=method, decisions=decisions)
    if result.error:
        return result
    solution = result.output
    summaries = []
    lengths = []
    for candidate in solution["candidates"]:
        verified = geometry.verify(problem.output, candidate)
        if verified.error:
            return verified
        if decisions:
            lengths = contacts(candidate, decisions)
            if lengths is None:
                return geometry.failure("verification_failed")
        summaries.append(geometry.candidate_summary(verified.output))
    measurements = solution["measurements"]
    if trial:
        if solution["status"] == "invalid":
            return issue()
        return Result(dict(**args, status=solution["status"], contact_mm=lengths,
                           attempts=measurements.get("attempts", 0),
                           deepest_placed=measurements.get("deepest_placed", 0)))
    if decisions:
        # A failed design choice is not evidence against the approved organization.
        if not summaries:
            return issue()
        measurements.update(placements=placements, contact_mm=lengths)
    summary = dict(project_version=work.versions["project"], brief_version=args["brief_version"],
                   topology_version=args["topology_version"], status=solution["status"],
                   blocked=solution["status"] != "feasible", candidates=summaries,
                   conflicts=[geometry.conflict_summary(item) for item in solution["conflicts"]])
    if _may_return_conflict(work) and len(solution["conflicts"]) == 1:
        conflict, = solution["conflicts"]
        feedback = None
        if solution["status"] == "infeasible":
            feedback = geometry.repair_summary(conflict)
        elif work.autonomous and solution["status"] == "unknown":
            feedback = geometry.unresolved_summary(conflict, solution["measurements"])
        if feedback:
            summary.update(blocked=False, conflicts=[feedback])
    report = dict(**solution, project_version=work.versions["project"], brief_version=args["brief_version"],
                  topology_version=args["topology_version"], rationale=args["rationale"],
                  task_id=work.task_id, blocked=summary["blocked"], summary=summary)
    return Result(summary, publish={"layout": report})


def make_role(*, method="rectangle"):
    """Bind an offline experiment at assembly time. Transport cannot choose a method."""
    if method not in ("rectangle", "partition", "propagate", "adaptive", "auto"):
        raise ValueError("method")
    tools = [commission]
    versions = dict(brief_version=VERSION, topology_version=VERSION)
    dependencies = dict(inputs=("project", "brief", "topology"), history=("revision",), offer_when_ready=True)
    placement = {}
    if method == "rectangle":
        placement = {"placements": PLACEMENTS}
        tools.append(checked("trial_layout", "只读试排已有接面。按任务书房间下标指定 room 紧贴 anchor 的哪侧。"
                             "返回同序实测共墙毫米长度。可换侧再试，不发布候选。",
                             record(**versions, **placement), lambda args, work: _solve(args, work, method, trial=True),
                             **dependencies))
    tools.append(checked("solve_layout", "按当前场地、任务书和组织求解并核验。rationale 只简述要核对的约束，"
                         "不复写坐标、原始数据、路径或标识串。未决交回 Lead，不自行重复求解。",
                         record(**versions, **placement, optional=tuple(placement), rationale=TEXT),
                         lambda args, work: _solve(args, work, method), **dependencies))
    return Role("Layout", "layout.md", tuple(tools), ("project", "brief", "topology", "revision"), ("layout",))


role = make_role()
