"""Offline local probes using only the M schedule. No historic organization or geometry."""

from .run import frozen
from tools.clinical import conditions, interfaces
from layout_engine.department import prototype


from tools.campus import gate_services
from layout_engine.cluster import compose, alternatives
from layout_engine.validation import measure
from layout_engine.site import anchors


def samples():
    for service, work, front, counters in [
        ("B", [("B07", "B08")], ["B01"], []),
        ("G", [("G02", "G03"), ("G04", "G05")], ["G01"], []),
        ("J", [("J02", "J03"), ("J03", "J04")], ["J02", "J01"], ["J02"]),
    ]:
        p = frozen("M")
        p["rooms"] = {k: r for k, r in p["rooms"].items() if r["service"] == service}
        links = [dict(a=a, b=b, mode="work") for a, b in work]
        care = conditions(p, [], "capacity") | dict(version=5)
        p.update(interfaces(p, care, links, counters))
        for network in ("single", "fork"):
            yield service, network, prototype(p, [service], front, network)


def offline(size, *, rotation=False):
    p = frozen(size)
    combos = (
        [[k] for k in p["services"]]
        if size != "S"
        else [["A", "E"], ["K", "J"], ["B", "G"], ["U", "W", "Y"]]
    )
    units = [dict(services=g, front=[], distribution="flexible") for g in combos]
    profile = conditions(p, [], "capacity") | dict(version=5, requirements=[])
    links = []
    if size == "M":
        for i in units:
            if i["services"] == ["B"]:
                i.update(front=["B01"], distribution="shared_foyer")
            if i["services"] == ["J"]:
                i.update(front=["J01", "J02"])
        links = [
            dict(a=a, b=b, mode="work")
            for a, b in [("B07", "B08"), ("G02", "G03"), ("G04", "G05"), ("J02", "J03"), ("J03", "J04")]
        ]
    o = dict(
        review=[],
        units=units,
        groups=[],
        to={k: v[0] for k, v in gate_services(p).items() if k != "main"},
        **{k: k for k in anchors(p)},
    ) | interfaces(p, profile, links, ["J02"] if size == "M" else [])
    c = dict(streets={"L": 2, "M": 1, "S": 1}[size], pitch=7.8, branch=2.6, street=3.2, gap=4)

    c["rotate_units"] = rotation
    plan = compose(p, o, c, alternatives(p, o, c))
    r = measure(p, o, plan)
    if r["errors"]:
        raise ValueError(r["errors"])
    return dict(control=c, intent=o, plan=plan, check=r)
