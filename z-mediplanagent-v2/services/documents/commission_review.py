"""Reconcile table rows with the submitted program, without assigning any rooms."""
from collections import Counter, defaultdict
import re

from .commission_tables import compact, table_functions


def _shared(name, zone, zones, notes):
    for note in notes:
        if name not in note or zone not in note or not re.search("共用|共享|合用", note):
            continue
        if re.search("(?:不|禁止|避免|不得|取消|拒绝|不能)[^,。;]{0,5}(?:共用|共享|合用)", note):
            continue
        if any(other != zone and other in note for other in zones):
            return True
    return False


def uncovered_uses(contract, draft, *, declarations=False):
    """Match repeated uses by zone or explicit sharing, not by global room count."""
    checklist = list(table_functions(contract))
    zones = defaultdict(set)
    for item in checklist:
        zones[item["name"]].add(item["zone"])
        zones[item["quote"]].add(item["zone"])
    by_use = defaultdict(set)
    submitted = set()
    for room in draft["rooms"]:
        name = room["function"]
        group = room.get("group")
        by_use[name].add(group if group in zones[name] else room["department"])
        submitted.add((name, room["department"]))
    if declarations:
        for row in draft["basis"].get("scope", ()):
            if (row["function"], row["department"]) not in submitted:
                by_use[row["function"]].add(row["department"])
    notes = [compact(note) for note in draft["assumptions"]]
    for index, item in enumerate(checklist):
        name, zone = item["name"], item["zone"]
        assigned = by_use[name] | by_use[item["quote"]]
        if not assigned or (len(zones[name]) > 1 and zone not in assigned
                            and not _shared(name, zone, zones[name], notes)):
            yield index, item


def _service(name):
    """A qualified estimate can identify a unique pool, never several pooled visits."""
    return re.sub("(?<=.)(?:门诊|复诊|初诊)$", "", name)


def _explained(notes, labels, expected, actual, pools):
    for note in notes:
        if not any(label in note for label in labels) or not re.search("待核|待确认|待复核", note):
            continue
        numbers = set(re.findall(r"[0-9]+(?:\.[0-9]+)?", note))
        if str(expected) not in numbers:
            continue
        if str(actual) in numbers:
            return True
        if not actual and re.search("并入|合并|计入", note) and any(name in note for name in pools):
            return True
    return False


def demand_reviews(contract, draft, report):
    """Report discrepancies, not new hard targets. Never include repeat service volume."""
    rows = [row for row in contract.get("spatial", {}).get("demand", ())
            if row["metric"] == "daily" and row["scope"] in ("department", "single_storey")]
    if not rows:
        return
    pools = {row["department"]: (i, report["departments"][i]["daily"])
             for i, row in enumerate(draft["basis"]["departments"]) if not row.get("service")}
    names = Counter(_service(r["name"]) for r in rows if r["scope"] == "department")
    notes = [compact(note) for note in draft["assumptions"]]
    for row in rows:
        if row["scope"] == "single_storey":
            actual, path, labels = report["daily"], "basis.daily", ("首层", "本层")
        else:
            name = row["name"]
            match = pools.get(name)
            if match is None and names[_service(name)] == 1:
                candidates = [pool for key, pool in pools.items() if _service(key) == _service(name)]
                if len(candidates) == 1:
                    match = candidates[0]
            index, actual = match if match is not None else (None, 0)
            path = f"basis.departments[{index}].daily" if match else "basis.departments"
            labels = (name,)
        if actual != row["value"] and not _explained(notes, labels, row["value"], actual, pools):
            yield dict(path=path, code="demand_review_required")
