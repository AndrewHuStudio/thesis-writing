"""Bind named uses and ordered route requirements identically at planning and replay."""
import re


def _activity(label):
    """Only compare the same activity at differently named service points."""
    if label in ("诊区", "回诊", "诊察", "接诊") or label.endswith(("诊室", "诊疗室")):
        return "诊察"
    service = re.sub(r"(?<=..)(?:窗口|服务台|区|室|位|处|点|台)$", "", label)
    if service in ("发药", "领药", "取药"):
        return "取药"
    return service


def narrative_steps(route, functions):
    """Extract ordered, affirmative milestones only. Leave alternatives for review."""
    if re.search("分别|或者|或|可选|可至|按需|若|必要时|视情况|也可|选择", route):
        return []
    route = re.split("避免|避开|绕开|不得|不经|不去|无需|禁止|不经过|不进入", route, maxsplit=1)[0]
    if not re.search("经|到|至|返回|回诊|前往|后|→", route):
        return []
    steps = []
    for label in re.split(r"依次|前往|返回|回到|经由|(?<!报)到|离院|[,、→从至经后再]", route):
        label = label.removeprefix("由")
        if not label:
            continue
        if label in functions and label not in ("诊室", "诊区"):
            alternatives = [label]
        else:
            activity = _activity(label)
            alternatives = [name for name in functions if _activity(name) == activity]
        if alternatives:
            steps.append(alternatives)
    return steps if len(steps) >= 2 else []


def ordered_stations(contract, rooms, scenarios):
    """Resolve each source milestone against this version of the room schedule."""
    sources = contract["spatial"]["scenarios"]
    if not any("ordered_uses" in row for row in sources):
        return
    uses = room_uses(contract["hard"], rooms)
    for row, source in zip(scenarios, sources, strict=True):
        if "ordered_uses" not in source:
            continue
        row["ordered_stations"] = [
            [r["id"] for r in rooms if row["actors"][0] in r["access"] and uses[r["id"]].intersection(names)]
            for names in source["ordered_uses"]]


def room_uses(hard, rooms):
    joint = {}
    for item in hard:
        if "joint" in item:
            joint.setdefault(item["joint"], set()).add(item["name"])
    return {r["id"]: {r["function"]}.union(joint.get(r["function"], ())) for r in rooms}


def matches(rule, trip, uses):
    if rule["actor"] != trip["actor"]:
        return False
    if "scenario_source" in rule and rule["scenario_source"] != trip.get("scenario_source"):
        return False
    actual = iter(uses[key] for key in trip["stops"])
    return all(any(stop in names for names in actual) for stop in rule["stops"])


def required_avoidance(hard, rooms, journeys):
    rules = [r for r in hard if r["kind"] == "route" and r.get("avoid")]
    if not rules:
        return {}
    uses = room_uses(hard, rooms)
    skipped = {}
    for rule in rules:
        excluded = {key for key, names in uses.items() if names.intersection(rule["avoid"])}
        for jid, trip in journeys.items():
            if matches(rule, trip, uses):
                skipped.setdefault(jid, set()).update(excluded)
    return skipped


def scenario_issues(scenarios, journeys):
    """A row can require multiple branches. Count paths, never renamed copies.

    Check attributable station order where known. Clinical suitability,
    clearance, separation and unparsed narrative still need review.
    """
    required = {row["source"]: row for row in scenarios}
    paths = {key: set() for key in required}
    for i, trip in enumerate(journeys):
        if "scenario_source" not in trip:
            continue
        key = trip["scenario_source"]
        if type(key) is not int or key not in required or trip["actor"] not in required[key]["actors"]:
            yield dict(path=f"journeys[{i}].scenario_source", code="unavailable_station")
            continue
        paths[key].add((trip["actor"], tuple(trip["stops"])))
    for i, (key, row) in enumerate(required.items()):
        if len(paths[key]) < row["count"] or set(row["actors"]) != {actor for actor, _ in paths[key]}:
            yield dict(path=f"journeys[{i}].scenario_source", code="missing")
        elif row.get("ordered_stations"):
            for _, stops in paths[key]:
                actual = iter(stops)
                if all(any(stop in options for stop in actual) for options in row["ordered_stations"]):
                    break
            else:
                index = next(j for j, trip in enumerate(journeys) if trip.get("scenario_source") == key)
                yield dict(path=f"journeys[{index}].stops", code="scenario_stops_mismatch")
