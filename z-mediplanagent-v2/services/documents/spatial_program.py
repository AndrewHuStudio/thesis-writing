"""Derive one planning summary from the current room schedule and source-bound facts."""
from collections import defaultdict
from fractions import Fraction
from .commission_tables import table_functions
from .journeys import ordered_stations, room_uses


def excluded_rooms(facts, rooms):
    for rule in facts.get("exclusions", ()):
        name = rule["function"]
        members = [i for i, r in enumerate(rooms) if r["function"].endswith(name)]
        yield dict(source=rule["source"], room_indices=members)


def observation_allocations(facts, rooms):
    """A named function takes precedence over an unqualified department label."""
    rules = facts.get("observation_allocations", ())
    by_service = {r["service"]: [] for r in rules if "service" in r}
    for i, room in enumerate(rooms):
        names = [name for name in by_service if room["function"].startswith(name)]
        service = max(names, key=len) if names else room["department"]
        if service in by_service:
            by_service[service].append(i)
    for rule in rules:
        if "each_function" in rule:
            members = [i for i, room in enumerate(rooms) if room["function"] == rule["each_function"]]
            if not members:
                yield dict(**rule, room_indices=[], allocated=0)
            for i in members:
                yield dict(**rule, room_indices=[i], allocated=rooms[i].get("observation_places", 0))
        else:
            members = by_service[rule["service"]]
            actual = sum(rooms[i].get("observation_places", 0) for i in members)
            yield dict(**rule, room_indices=members, allocated=actual)


def _sum(rooms, indices, key):
    total = sum(Fraction(str(rooms[i][key])) for i in indices)
    if total.denominator == 1:
        return int(total)
    return float(total)


def room_area_range(rooms, indices=None):
    """Sum the declared room areas only, preserving decimal input precision."""
    selected = range(len(rooms)) if indices is None else tuple(indices)
    return [_sum(rooms, selected, field) for field in ("min_area", "max_area")]


def _area_review(area, target):
    lower, upper = (Fraction(str(n)) for n in area)
    low = Fraction(str(target["min_area"]))
    high = Fraction(str(target["max_area"]))
    if low > upper:
        return dict(status="below", gap_m2=float(low - upper))
    if high < lower:
        return dict(status="above", gap_m2=float(lower - high))
    return dict(status="overlap", gap_m2=0)


def demand_rows(spatial, *, named):
    fields = ("source", "scope", "metric", "value", "estimated")
    for row in spatial["demand"]:
        item = {key: row[key] for key in fields}
        if named and row["scope"] == "department":
            item["name"] = row["name"]
        yield item


def planning_context(contract, *, include_functions=True):
    """Project source-bound planning fields. Only Analyst receives the table checklist."""
    spatial = contract.get("spatial", {})
    result = {}
    if include_functions and spatial.get("function_sources"):
        result["functions"] = list(table_functions(contract))
    if "demand" in spatial:
        result["demand"] = list(demand_rows(spatial, named=include_functions))
    if "scenarios" in spatial:
        fields = ("source", "review_sources", "actors", "count", "review_required")
        result["scenarios"] = [{k: row[k] for k in fields if k in row} for row in spatial["scenarios"]]
    return result


def derive(contract, basis, rooms):
    """Use the submitted department and group identities. No group is implied by room type."""
    spatial = contract.get("spatial", {})
    restrictions = [r for r in contract.get("hard", ()) if r["kind"] == "route" and r.get("avoid")]
    measures = contract.get("measures", [])
    targets = basis.get("area_targets", [])
    if not (spatial or restrictions or measures or targets
            or any("group" in r or "observation_places" in r for r in rooms)):
        return None
    by_department = defaultdict(list)
    groups = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(rooms):
        dept = row["department"]
        by_department[dept].append(i)
        groups[dept][row.get("group")].append(i)

    requested = {(row["department"], row.get("group")): i for i, row in enumerate(targets)}

    def aggregate(indices):
        return dict(use_area_m2=room_area_range(rooms, indices),
                    positions=sum(rooms[i]["positions"] for i in indices),
                    observation_places=sum(rooms[i].get("observation_places", 0) for i in indices))

    def budget(row, name, group):
        key = (name, group)
        if key in requested:
            i = requested.pop(key)
            row["area_review"] = dict(target=i, **_area_review(row["use_area_m2"], targets[i]))

    departments = []
    pools = {d["department"]: i for i, d in enumerate(basis["departments"])}
    for name, indices in by_department.items():
        row = dict(department=name, pool_index=pools.get(name), groups=[], **aggregate(indices))
        budget(row, name, None)
        for group, members in groups[name].items():
            child = dict(group=group, room_indices=members, **aggregate(members))
            if group is not None:
                budget(child, name, group)
            row["groups"].append(child)
        departments.append(row)

    hospital = dict(beds=[m for m in measures if m["metric"] == "beds"],
                    area_targets=[m for m in measures if m.get("scope") == "hospital"])
    floor = dict(**aggregate(range(len(rooms))), indoor_count=len(rooms),
                 count_targets=spatial.get("indoor_counts", []),
                 gross_targets=[m for m in measures if m.get("scope") == "single_storey"],
                 gross_status="unverified",
                 observation_targets=spatial.get("observations", []),
                 observation_allocations=list(observation_allocations(spatial, rooms)),
                 capacity_exclusions=list(excluded_rooms(spatial, rooms)))
    outdoor = dict(spaces=spatial.get("outdoor", []), area_references=spatial.get("outdoor_areas", []))
    result = dict(hospital=hospital, floor=floor, departments=departments, outdoor=outdoor,
                  unassigned_targets=list(requested.values()))
    result.update(planning_context(contract, include_functions=False))
    if "scenarios" in result:
        ordered_stations(contract, rooms, result["scenarios"])
    if restrictions or spatial.get("waiting") or spatial.get("circulation_review"):
        review = set(spatial.get("circulation_review", ()))
        avoidance = []
        uses = room_uses(contract["hard"], rooms) if restrictions else {}
        for rule in restrictions:
            names = set(rule["avoid"])
            members = [i for i, r in enumerate(rooms) if names.intersection(uses[r["id"]])]
            if not names.issubset(set().union(*uses.values())):
                review.add(rule["source"])
            avoidance.append(dict(source=rule["source"], actor=rule["actor"], room_indices=members))
        result["circulation"] = dict(
            waiting=[dict(rule, room_indices=[i for i, room in enumerate(rooms)
                                             if room["function"] == rule["function"]])
                     for rule in spatial.get("waiting", ())],
            avoidance=avoidance, review_sources=sorted(review))
    return result


def group_interfaces(brief, topology):
    """Report actual group crossings, without converting membership into required edges."""
    program = brief.get("audit", {}).get("spatial_program")
    if not program:
        return []
    groups, by_room = [], {}
    rooms = brief["rooms"]
    for department in program["departments"]:
        for group in department["groups"]:
            if group["group"] is None:
                continue
            item = dict(department=department["department"], group=group["group"],
                        link_indices=[], entrance_indices=[])
            groups.append(item)
            for i in group["room_indices"]:
                by_room[rooms[i]["id"]] = item
    for index, link in enumerate(topology["links"]):
        a, b = by_room.get(link["a"]), by_room.get(link["b"])
        if a is not b:
            field = "indirect_link_indices" if link["kind"] == "indirect" else "link_indices"
            for item in (a, b):
                if item is not None:
                    item.setdefault(field, []).append(index)
    for index, entry in enumerate(topology["entrances"]):
        item = by_room.get(entry["room"])
        if item is not None:
            item["entrance_indices"].append(index)
    return groups
