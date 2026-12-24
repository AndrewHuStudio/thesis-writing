"""Reserve a floor before local embedding. Keep all verified witnesses in discovery order."""

from concurrent.futures import ThreadPoolExecutor
from math import ceil
from time import perf_counter
from .floor_concept import massing, resolve, front, constraints
from .coordination_graph import coordinate
from .orthogonal import embed
from .unit_fit import local
from .front_options import inventory, shortlist
from .concept_grid import review_with_grid
from .floor_concept import structural_limits
from .cold_floor import refit
from .validation import measure


def propose(g, sizes, guide, unit, keys, control):
    faces = front(g, unit, guide)
    graph, rooms = local(g, sizes, keys, faces)
    r = guide[unit]
    size = [ceil((r[j + 2] - r[j]) * 0.118) for j in (0, 1)]
    site = dict(size=size, cover=True, envelope=True, workers=1, first=True)
    result = embed(graph, rooms, site, budget=control["local"], seed=control["seed"], attempts=5)
    if result["status"] == "verified":
        faces = {k: result["check"]["faces"][k] for k in faces}
    return dict(unit=unit, graph=graph, ports=faces, site=site, result=result, pattern=list(faces.values()))


def solve(data, control, bind, trace=lambda *args: None):
    start = perf_counter()
    p, c = data["brief"]["problem"], data["concept"]
    seed = control["seed"]
    g, sizes = data["graph"], data["sizes"]
    guide, units = massing(p, g, sizes, c, seed, control["macro"])
    trace("coarse", guide)
    events, passed = [], []

    def finish(**kwargs):
        return dict(control=control, coarse=guide, events=events, seconds=perf_counter() - start, **kwargs)

    if "state" not in guide:
        return finish(errors=["massing", guide["status"]])

    def guard(m, bounds):
        structural_limits(m, {k: v for k, v in bounds.items() if not k.startswith("#")}, c)

    cache = {}
    for phase in range(control["phases"]):
        guide_state = guide["state"]
        graph, specs, selected = resolve(g, sizes, c, guide_state, units, phase)
        graph = bind(data["brief"], graph, specs)
        intent = dict(version=graph["version"], graph=graph, sizes=specs, internal=data["internal"], concept=c)
        trace(f"intent-{phase}", dict(intent=intent, selected=selected))
        guided = {}
        for u in sorted(units):
            key = (u, selected.get(u))
            if key not in cache:
                one = propose(
                    graph,
                    specs,
                    guide_state,
                    u,
                    list(k for k, v in graph["nodes"].items() if v["group"] == u),
                    control,
                )
                cache[key] = [one, None]
                trace(f"front-{phase}-{u}", one)
            guided[u] = cache[key][0]
        exclusions = {}
        for turn in range(control["rounds"]):
            step = seed + phase * control["rounds"] + turn
            event = dict(phase=phase, turn=turn, selected=selected)
            events.append(event)
            pending = [
                u
                for u, one in guided.items()
                if cache[u, selected.get(u)][1] is None and (turn or one["result"]["status"] != "verified")
            ]
            with ThreadPoolExecutor(max_workers=3) as executor:
                jobs = {u: executor.submit(inventory, graph, specs, u, control) for u in pending}
                for u, job in jobs.items():
                    cache[u, selected.get(u)][1] = job.result()
                    trace(f"local-{phase}-{u}", job.result())
            pool, indices = {}, {}
            for u, one in guided.items():
                if turn == 0 and one["result"]["status"] == "verified":
                    pool[u], indices[u] = [one], [-1]
                    continue
                pair = cache[u, selected.get(u)]
                ids = shortlist(pair[1], max(0, (turn - 1) // 2))
                pool[u], indices[u] = [pair[1][i] for i in ids], ids
                if not ids and one["result"]["status"] == "verified":
                    pool[u], indices[u] = [one], [-1]
                elif not ids:
                    event.update(errors=["missing_embedding", u], status=[x["result"]["status"] for x in pair[1]])
                    break
            if "errors" in event:
                trace(f"trial-{phase}-{turn}", event)
                break
            prior = exclusions.setdefault(tuple(tuple(v) for v in indices.values()), [])

            def layout(m, regions):
                if turn == 0:
                    constraints(c, guide_state, archived=control.get("archived_extents", False))(m, regions)
                else:
                    structural_limits(m, regions, c)

            position = coordinate(
                p,
                graph,
                specs,
                pool,
                budget=control["global"],
                seed=step,
                excluded=prior,
                clearance=control["clearance"] if turn % 2 else 0,
                constrain=layout,
            )
            event.update(inventory=indices, position=position)
            if "state" in position:
                prior.append(position["state"])
                row = review_with_grid(p, graph, specs, position, c["pitch"], step)
                event["initial"] = row
                if row.get("gaps"):
                    row, event["repairs"] = refit(
                        p,
                        graph,
                        specs,
                        position,
                        row,
                        control,
                        step,
                        constrain=guard,
                        evaluate=review_with_grid,
                    )
                if not row["errors"]:
                    check = measure(p, intent, row["plan"])
                    errors = check["errors"]
                    row = row | dict(check=check, errors=errors)
                event.update(errors=row["errors"])
                if not row["errors"]:
                    passed.append(
                        dict(
                            phase=phase,
                            turn=turn,
                            intent=intent,
                            plan=row["plan"],
                            check=row["check"],
                            selected=selected,
                        )
                    )
            else:
                event["errors"] = [position["status"]]
            trace(f"trial-{phase}-{turn}", event)
            if len(passed) >= control["keep"]:
                break
        if len(passed) >= control["keep"]:
            break
    if not passed:
        return finish(errors=["search limit", events[-1]["errors"]])
    return finish(errors=[], candidates=passed)
