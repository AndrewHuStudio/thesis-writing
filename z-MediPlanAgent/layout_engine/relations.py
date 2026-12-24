"""Read as-built, role-sensitive links; a touching face is not a door."""

from .openings import common
from .packing import Conflict


def logical(k):
    return "FOY" if k == "$hall" else k


def edge(a, b):
    return tuple(sorted([logical(a), logical(b)]))


def pairs(items):
    return {edge(a, b) for a, b in items}


def expected(org):
    return pairs([*org["links"], *org["attach"].items()])


def validate_policy(org, hubs, commons):
    circulation = set(hubs) | set(commons)
    owners = {k: h for h, hub in hubs.items() for k in hub["rooms"]}
    for k, dest in org.get("work_doors", {}).items():
        if k not in owners or dest not in circulation or owners[k] == dest:
            raise Conflict("second staff port needs room and different corridor", k, dest)
    allowed = pairs(org.get("allow", []))
    deny = pairs(org.get("forbid", []))
    for a, b in allowed | deny:
        if a == b or not {a, b} <= circulation:
            raise Conflict("extra/forbidden links use distinct circulation IDs", a, b)
    if (expected(org) | allowed) & deny:
        raise Conflict("conflicting access intent", *sorted((expected(org) | allowed) & deny))


def permitted(org, a, b):
    if "allow" not in org:
        return True
    return edge(a, b) in (expected(org) | pairs(org["allow"])) and edge(a, b) not in pairs(
        org.get("forbid", [])
    )


def link_report(org, plan):
    opened = pairs((d["a"], d["b"]) for d in plan["doors"] if d["kind"] == "open")
    staff = pairs((d["a"], d["b"]) for d in plan["doors"] if d["kind"] == "staff")
    direct = pairs((d["a"], d["b"]) for d in plan["doors"] if d["kind"] == "direct")
    public = expected(org)
    needed = pairs(org.get("work_doors", {}).items())
    mandated = pairs(org["direct"])
    extra = opened - public
    denied = opened & pairs(org.get("forbid", []))
    lost = (public - opened) | (needed - staff) | (mandated - direct)

    def rows(keys):
        return [list(e) for e in sorted(keys)]

    return {
        "required": len(public | needed | mandated),
        "missing": rows(lost),
        "additional": rows(extra),
        "forbidden": rows(denied),
        "unapproved": rows(extra - pairs(org.get("allow", []))),
        "work": rows(staff & needed),
    }


def work_options(plan):
    result = {}
    for key, hub in plan["access"].items():
        targets = []
        for k, r in plan["boxes"].items():
            if k == hub or plan["kinds"][k] == "room":
                continue
            wall = common(plan["boxes"][key], r)
            if wall and wall[3] - wall[2] >= 1.56:
                targets.append(logical(k))
        if targets:
            result[key] = sorted(targets)
    return result
