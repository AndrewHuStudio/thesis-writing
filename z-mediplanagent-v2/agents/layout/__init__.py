"""Layout submits the organization and shares only verified candidate summaries."""
from core.contracts import Result, Role
from tools import geometry
from tools.inputs import TEXT, VERSION, checked, record
from .._commission import commission


def _solve(args, work):
    problem = geometry.inputs(work, args["brief_version"], args["topology_version"])
    if problem.error:
        return problem
    result = geometry.solve(problem.output)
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
    report = {**args, **solution, "project_version": work.versions["project"],
              "task_id": work.task_id, "blocked": summary["blocked"], "summary": summary}
    return Result(summary, publish={"layout": report})


role = Role("Layout", "layout.md", (
    commission,
    checked("solve_layout", "按当前场地、任务书和组织求解并核验。只返回候选或冲突摘要，未决停止。",
            record(brief_version=VERSION, topology_version=VERSION, rationale=TEXT), _solve,
            inputs=("project", "brief", "topology"), history=("revision",)),
), ("project", "brief", "topology", "revision"), ("layout",))
