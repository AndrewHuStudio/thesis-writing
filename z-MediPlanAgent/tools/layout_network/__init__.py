"""Relayout of a measured programme. No access to archive files or reference room coordinates."""

import networkx as nx
from shapely.affinity import affine_transform

from . import bands, branches, concourse, facade, feeders, halls, links, loops, returns, street
from .campus import Campus, banks
from .frame import Frame, infer
from .infill import infill
from .program import Unsupported
from .rails import Network, choice, orient


def network_geometry(records, *, reverse=False, order="balanced", compact=True, shape=1.10):
    """Select a supported organization from rail contacts, court count and facade normals."""
    policy = dict(reverse=reverse, order=order, compact=compact, shape=shape, fit=True)
    trial = Campus(records, policy)
    banks_found = banks(trial)
    if len(banks_found) >= 2 and any(b["gates"] for b in banks_found) and len(trial.fixed) > 1:
        method = "court banks"
        p = trial
        p.choose()
        p.parallel()
        returns.return_bank(p)
        returns.dispensary(p)
        street.street(p)
        facade.tangent(p)
        facade.receiving(p)
        facade.curved_entry(p)
        facade.wedge(p)
        p.finish_boundary()
    elif choice(trial.info) == "parallel feeders" and len(records["site"]["courts"]) >= 2:
        method = "parallel feeders"
        oriented, inverse = orient(records)
        p = Network(oriented, policy)
        p.axes()
        feeders.feeders(p)
        concourse.concourse(p)
        gate, left = loops.imaging(p)
        end = loops.transfer(p, gate, left)
        loops.terminal(p, end)
        p.services = nx.Graph([(r["source"], r["target"]) for r in p.edges if r["type"] == "service"])
        infill(p)
        if inverse:
            p.cells = {k: affine_transform(g, inverse) for k, g in p.cells.items()}
    else:
        graph = infer(trial)
        if len(graph["paired"]) == 2 and len({v["axis"] for v in graph["faces"]}) > 1:
            method = "paired rails"
            p = Frame(records, policy)
            p.roles()
            links.spine(p)
            links.head(p)
            bands.terminal(p)
            front, back = bands.wing(p)
            branches.clinics(p, front, back)
            branches.terminal_lobby(p, back)
            branches.ticket_hall(p)
            infill(p)
        elif len(trial.classify()["spines"]) == 2 and trial.cores:
            method = "projecting arms"
            p = trial
            radial = max(p.area[k] for k in p.hubs) / p.free.area > 0.1 and any(
                g.area < g.envelope.area * 0.75 for g in p.cores.values()
            )
            policy.update(mode="radial" if radial else "frontage", flip=reverse, aspect=shape)
            halls.build(p, policy)
        else:
            raise Unsupported("No anchored bank, paired rails, parallel feeders or two projecting arms")
    if set(p.cells) != set(p.area):
        raise Unsupported("Missing programme instances: " + str(sorted(set(p.area) - p.cells.keys())))
    return p.cells, {"method": method, "options": policy, "decisions": p.log}
