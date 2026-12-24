"""Offline revision following full staff-access audit. Keeps all existing requirements."""

from .traffic_cases import node, STAFF
from .whole_intent import WASTE


def revise(g, s):
    nodes = g["nodes"].copy()
    edges = list(g["relations"])
    sizes = s.copy()
    for key, title, unit, low, cap in [
        ("isolation", "污洗前室", "dirty", 13, 36),
        ("worklink", "医护联系", "K", 11.5, 35),
    ]:
        nodes[key] = node(title, unit, "traffic")
        sizes[key] = dict(area=low, cap=cap, short=2.4, aspect=8)

    def add(a, b, roles):
        edges.append(
            dict(
                a=a,
                b=b,
                roles=roles,
                id=f"access-{a}-{b}",
                level="must",
                type="door",
                source="research",
                basis="从医护入口进入，不借道其他功能房",
            )
        )

    for k in ["W04", "W06", "support"]:
        add("isolation", k, WASTE)
    add("support", "Z07", WASTE)
    for a, b in [
        ("care", "worklink"),
        ("support", "worklink"),
        ("clinic", "K04"),
        ("hall", "J02"),
        ("hall", "J03"),
    ]:
        add(a, b, STAFF)
    return g | dict(nodes=nodes, relations=edges), sizes
