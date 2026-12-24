"""The same explicit interface policy drives doors, permissions and verification."""

from collections import defaultdict
from .openings import common
from .packing import Conflict
from .openings import join_with_clearance

ROLE_SETS = {
    "patient": ["patient", "staff"],
    "work": ["staff"],
    "return": ["staff"],
    "supply": ["staff", "logistics"],
    "disposal": ["staff", "waste"],
}


def role(name):
    return name if name in {"staff", "logistics", "waste"} else "patient"


def policies(p, care):
    """A stop grants access to that destination only, never a right of transit."""
    required = defaultdict(set)
    for trip in p.get("trips", []):
        for k in trip["stops"]:
            required[k].add(role(trip["role"]))
    for e in care["links"]:
        if e["mode"] in {"supply", "disposal"}:
            for k in (e["a"], e["b"]):
                required[k].update(ROLE_SETS[e["mode"]])
    result = {}
    for k, spec in care["rooms"].items():
        internal = spec["kind"] in {
            "staff_support",
            "service_work_area",
            "storage",
            "waste_handling",
            "pharmacy",
            "medication_preparation",
            "office",
            "building_services",
            "hospital_logistics",
        } or p["rooms"][k]["zone"] in {"Z11", "Z12", "Z13"}
        roles = required[k] | {"staff"}
        if not internal:
            roles.add("patient")
        if k in care["windows"]:
            roles.discard("patient")
        result[k] = ("public" if "patient" in roles else "staff", sorted(roles))
    return result


def connect(p, care, plan, fit, join):
    policy = policies(p, care)
    for k, hub in plan["access"].items():
        kind, roles = policy[k]
        if k in care["windows"]:
            wall = common(plan["boxes"][k], plan["boxes"][hub])
            if not wall:
                raise Conflict("no counter frontage", k)
            dim, c, lo, hi = wall
            for f in (0.5, 0.42, 0.58, 0.35, 0.65):
                cut = lo + (hi - lo) * f
                before = len(plan["doors"])
                try:
                    window = fit(k, hub, (dim, c, lo, cut), "window", 1.05)
                    door = fit(k, hub, (dim, c, cut, hi), "staff", 1.0)
                except Conflict:
                    del plan["doors"][before:]
                    continue
                window["roles"] = ["patient"]
                break
            else:
                raise Conflict("counter needs more clear wall", k, round(hi - lo, 2))
        else:
            size = 1.45 if p["rooms"][k]["area"] >= 45 else 1.1
            door = join_with_clearance(join, k, hub, kind, size)
        door["roles"] = roles
    for k in care.get("street_doors", []):
        street = next(
            (
                h
                for h in plan["boxes"]
                if h.startswith("$street") and common(plan["boxes"][k], plan["boxes"][h])
            ),
            None,
        )
        if not street or policy[k][0] != "public":
            raise Conflict("public street interface", k)
        join_with_clearance(join, k, street, "public", 1.1)["roles"] = policy[k][1]
    for k in care.get("lobby_doors", []):
        kind, roles = policy[k]
        join_with_clearance(join, k, "$hall", kind, 1.1)["roles"] = roles
    for link in care["links"]:
        a, b, m = link["a"], link["b"], link["mode"]
        if m in ROLE_SETS:
            join_with_clearance(join, a, b, "direct", 1.1)["roles"] = sorted(ROLE_SETS[m])


def verify(p, care, plan):
    errors = []
    expected = {}
    for k, (kind, roles) in policies(p, care).items():
        hub = plan["access"].get(k)
        expected[k, hub, kind] = roles
        if k in care.get("street_doors", []):
            street = next(
                (
                    h
                    for h in plan["boxes"]
                    if h.startswith("$street")
                    and k in plan["boxes"]
                    and common(plan["boxes"][k], plan["boxes"][h])
                ),
                None,
            )
            if not street or kind != "public":
                errors.append("missing street frontage " + k)
            else:
                expected[k, street, kind] = roles
        if k in care.get("lobby_doors", []):
            expected[k, "$hall", kind] = roles
        if k in care["windows"]:
            expected[k, hub, "window"] = ["patient"]
    for e in care["links"]:
        a, b, m = e["a"], e["b"], e["mode"]
        if m in ROLE_SETS:
            expected[a, b, "direct"] = sorted(ROLE_SETS[m])
        if m in {"wall", "avoid"} and not {a, b} <= plan["boxes"].keys():
            errors.append(f"missing room for {a} {b}")
            continue
        if m == "avoid" and common(plan["boxes"][a], plan["boxes"][b]):
            errors.append(f"unwanted shared wall {a} {b}")
        if m == "wall" and not common(plan["boxes"][a], plan["boxes"][b]):
            errors.append(f"missing wall {a} {b}")
        if m == "return" and not (
            plan["access"].get(a, "").startswith("$bay") and plan["access"].get(a) == plan["access"].get(b)
        ):
            errors.append(f"missing return {a} {b}")
    for d in plan["doors"]:
        a, b, k = d["a"], d["b"], d["kind"]
        if a not in p["rooms"] and b not in p["rooms"]:
            continue
        if (a, b, k) not in expected or d.get("roles") != expected.pop((a, b, k)):
            errors.append(f"unauthorized opening {a} {b} {k}")
    errors.extend(f"missing {k} {a} {b}" for a, b, k in expected)
    return errors
