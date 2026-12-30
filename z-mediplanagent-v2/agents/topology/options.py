"""Read-only comparison of design choices, without publishing or choosing a winner."""
from core.contracts import Result
from core.records import require_current
from shared.spatial_program import group_interfaces
from shared.spatial.inputs import Unsupported, read
from shared.spatial.precheck import check_area, check_organization_graph


def expand_links(option):
    """One compact declaration can authorize several explicit, individually checked pairs."""
    links, origins = [], []
    for index, row in enumerate(option["links"]):
        grouped = isinstance(row["b"], list)
        path = f"links[{index}]"
        for j, target in enumerate(row["b"] if grouped else [row["b"]]):
            links.append(dict(row, b=target))
            origins.append((path, f"{path}.b[{j}]" if grouped else None))
    return dict(option, links=links), origins


def _identity(problem):
    # Room IDs belong to the same brief. Reverse links, reasons and array order are immaterial.
    links = frozenset((frozenset((r["a"], r["b"])), r["kind"], frozenset(r["actors"])) for r in problem.links)
    entries = frozenset((e["id"], e["room"], frozenset(e["actors"])) for e in problem.entries)
    routes = frozenset((jid, rule.get("entrance"), tuple(rule.get("via", ())), frozenset(rule.get("avoid", ())))
                       for jid, rule in problem.journey_routes.items())
    services = frozenset((key, frozenset(served)) for key, served in problem.waiting_services.items())
    return links, entries, routes, services


def _measure(problem, single_box):
    _, conflict = check_area(problem)
    if conflict:
        return dict(status="rejected", code=conflict["code"])
    journeys, waiting, conflict = check_organization_graph(problem, single_box=single_box)
    if conflict:
        return dict(status="rejected", code=conflict["code"])
    return dict(status="necessary_checks_passed",
                journey_doors=sum(len(p)-1 for p in journeys.values()),
                waiting_doors=sum(len(p)-1 for services in waiting.paths.values() for p in services.values()),
                assigned_entrances=sum(bool(r.get("entrance")) for r in problem.journey_routes.values()),
                waiting_pairs=sum(map(len, waiting.paths.values())),
                outdoor_pending=bool(problem.outdoor),
                circulation_pending=bool(problem.circulation_review))


def compare(args, work, *, single_box=True):
    stale = require_current(work, brief=args["brief_version"])
    if stale:
        return stale
    brief = work.data["brief"]
    stale = require_current(work, project=brief["project_version"])
    if stale:
        return stale
    site = work.data["project"].get("layout_site")
    if not site:
        return Result(dict(owner="Topology", key="project"), error="missing_dependency")
    results, seen = [], {}
    for option in args["options"]:
        option, _ = expand_links(option)
        try:
            interfaces = group_interfaces(brief, option)
            problem = read(site, brief, option | {"group_interfaces": interfaces})
        except Unsupported:
            results.append(dict(status="unresolved", code="unsupported_geometry"))
            continue
        except ValueError:
            results.append(dict(status="rejected", code="geometry_input"))
            continue
        identity = _identity(problem)
        if identity in seen:
            first = seen[identity]
            results.append(dict(results[first], same_as=first))
        else:
            seen[identity] = len(results)
            results.append(_measure(problem, single_box))
    return Result(dict(brief_version=args["brief_version"], comparison=results))
