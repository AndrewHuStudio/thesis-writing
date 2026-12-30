"""Layout submits the organization and shares only verified candidate summaries."""
from core.contracts import Result, Role
from shared import geometry
from core.schema import TEXT, VERSION, checked, record
from .._commission import commission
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


def _solve(args, work, method):
    problem = geometry.inputs(work, args["brief_version"], args["topology_version"])
    if problem.error:
        return problem
    result = solve(problem.output, method=method)
    if result.error:
        return result
    solution = result.output
    summaries = []
    for candidate in solution["candidates"]:
        verified = geometry.verify(problem.output, candidate)
        if verified.error:
            return verified
        summaries.append(geometry.candidate_summary(verified.output))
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
    report = {**args, **solution, "project_version": work.versions["project"],
              "task_id": work.task_id, "blocked": summary["blocked"], "summary": summary}
    return Result(summary, publish={"layout": report})


def make_role(*, method="rectangle"):
    """Bind an offline experiment at assembly time. Transport cannot choose a method."""
    if method not in ("rectangle", "partition", "propagate", "adaptive", "auto"):
        raise ValueError("method")
    return Role("Layout", "layout.md", (
        commission,
        checked("solve_layout", "按当前场地、任务书和组织求解并核验。rationale 只简述要核对的约束，"
                "不复写坐标、原始数据、路径或标识串。未决交回 Lead，不自行重复求解。",
                record(brief_version=VERSION, topology_version=VERSION, rationale=TEXT),
                lambda args, work: _solve(args, work, method),
                inputs=("project", "brief", "topology"), history=("revision",), offer_when_ready=True),
    ), ("project", "brief", "topology", "revision"), ("layout",))


role = make_role()
