"""Reviewed destinations of the M programme, including its department projections."""

from .traffic_review import distances

# Explicit service records. A zone's default 'examination' is insufficient:
# the sample receiver and wash-up room share that classification.
EXAMS = {
    "E05": "妇科检查",
    "G02": "CT机房",
    "G04": "DR机房",
    "G06": "超声1",
    "G07": "超声2",
    "G08": "心电",
    "H02": "采血1",
    "H03": "采血2",
}


def destinations(p):
    return {
        k for k, r in p["rooms"].items() if k in EXAMS and r.get("name") == EXAMS[k] and r.get("service") == k[0]
    }


def missing(p, net, transit, windows):
    """A service window is a terminal outside the counter, never a passage."""
    graph = net.copy()
    for a, b in windows:
        graph.add_edge(a, "$" + b)
    graph.add_node("@main")
    reach = distances(graph, "@main", set(transit))
    required = destinations(p) | {"$" + b for _, b in windows}
    return sorted(required - reach.keys())
