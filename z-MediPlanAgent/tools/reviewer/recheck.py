"""Match issues by actual service targets. Never infer improvements on lost coverage."""

from collections import Counter, defaultdict

from core.feedback import issue_id
from tools.reviewer.changes import signature


def coverage(report):
    total = len(report["routes"])
    controls = sum(r["role"] == "main_counter" for r in report["routes"])
    return dict(all_tasks=total, main_counter_controls=controls, excluding_controls=total-controls,
                skipped=len(report["skipped"]))


def shared_distance(report):
    counts = Counter(r["role"] for r in report["routes"])
    return [dict(roles=row["roles"], metres=round(row["sharedM"], 3),
                 tasks_by_role={role: counts[role] for role in row["roles"]},
                 scope="两类各自全部室内任务的路径先分别求并集，再取交集长度。统计覆盖全楼层，不限于候诊区或穿候诊任务。")
            for row in report["contacts"]]


def comparison(before, after):
    def rooms(view):
        return {(r["id"], r["group"], r["kind"], r["name"]) for r in view["rooms"]}

    def tasks(view):
        return Counter((r["role"], r["target"], tuple(s for s in r["stops"] if s not in r["entryIds"]))
                       for r in view["routes"])

    result = dict(before=before["sources"], after=after["sources"],
                  beforePlan=before["planId"], afterPlan=after["planId"])
    reasons = []
    if before["method"] != after["method"] or before["frame"] != after["frame"]:
        reasons.append("changed_frame_or_method")
    if before["sources"].get("design_brief") != after["sources"].get("design_brief"):
        reasons.append("changed_commission")
    if rooms(before) - rooms(after):
        reasons.append("lost_or_reassigned_rooms")
    if signature(before) != signature(after) or tasks(before) != tasks(after):
        reasons.append("changed_services")
    if before["skipped"] or after["skipped"] or not after["routes"]:
        reasons.append("incomplete_coverage")
    if reasons:
        return result | dict(status="not_comparable", reasons=reasons)

    def issues(view):
        routes = {r["id"]: r for r in view["routes"]}
        groups = defaultdict(list)
        for issue in view["issues"]:
            targets = [(routes[k]["role"], routes[k]["target"]) for k in issue["routeIds"]]
            identity = (issue["code"], tuple(sorted(targets or issue["roomIds"])))
            groups[identity].append(issue["id"])
        return groups

    prior, current = issues(before), issues(after)
    checked = []
    for k, group in prior.items():
        for old in group:
            hit = current[k].pop(0) if current[k] else None
            checked.append(dict(before=old, after=hit, status="open" if hit else "resolved"))
    delta = {}
    for role, row in after["indoor"].items():
        for field in ("meanM", "maxM"):
            delta[f"{role}.{field}"] = round(row[field] - before["indoor"][role][field], 3)
    for row in after["contacts"]:
        old = next((v for v in before["contacts"] if v["roles"] == row["roles"]), None)
        if old:
            delta[".".join(row["roles"]) + ".sharedM"] = round(row["sharedM"] - old["sharedM"], 3)
    return result | dict(status="unchanged" if before["planId"] == after["planId"] else "compared",
                         checks=checked, new=[item for group in current.values() for item in group],
                         open=len(after["issues"]), deltaM=delta,
                         shorter=[k for k, v in delta.items() if v < 0],
                         longer=[k for k, v in delta.items() if v > 0])


def feedback(report, ref):
    routes = {r["id"]: r for r in report["routes"]}
    for row in report["issues"]:
        trips = [routes[k] for k in row["routeIds"]]
        targets = [r["target"] for r in trips]
        spaces = sorted(set(row["roomIds"] + targets))
        yield dict(issue_id=issue_id("floor_layout", row["code"], [report["planId"], row["id"], *spaces]),
                   source_agent="reviewer", suggested_agent=row["owner"], status="open",
                   severity="info" if row["severity"] == "notice" else row["severity"],
                   artifact_refs=[ref, dict(key="floor_layout", revision=report["sources"]["floor_layout"])],
                   affected_entities=spaces, affected_count=len(spaces),
                   evidence=dict(code=row["code"], finding=row["id"], title=row["title"],
                                 routeIds=row["routeIds"], targets=targets, entryIds=row["entryIds"],
                                 doorIds=sorted({k for r in trips for k in r["doorIds"]}),
                                 bounds=row["bounds"], request=row["suggestion"], method=report["method"]))


COMPARE_FLOORS = "compare_floor_versions"


def comparison_tool(store):
    from core.tools import REVISION, Tool, object_schema
    from tools.layout_contract import POSITIVE_REVISION

    schema = object_schema(before=POSITIVE_REVISION, after=POSITIVE_REVISION)
    schema["properties"]["offset"] = REVISION
    return Tool(COMPARE_FLOORS, "Compare archived and current Layout18 floor revisions. "
                "Rooms, openings, connections, services, routes and issues. Read only, not a formal report.",
                schema, lambda args: compare_floors(store, args), observation=True)


def floor_changes(floors, views):
    from tools.reviewer.scene import differences, index

    rooms = differences(*views)["rooms"]
    left, right = [index(v["rooms"]) for v in views]
    a, b = [index(f["plan"]["rooms"]) for f in floors]
    changes = dict(added_rooms=rooms["added"], removed_rooms=rooms["removed"])
    common = sorted(left.keys() & right.keys())
    def centre(row):
        points = row["points"]
        return [round((min(axis) + max(axis)) / 2, 5) for axis in zip(*points)]

    changes["moved_rooms"] = [dict(id=k, group=right[k]["group"], name=right[k]["name"],
                                   beforeXY=centre(left[k]), afterXY=centre(right[k]))
                              for k in common if centre(left[k]) != centre(right[k])]
    changes["reshaped_rooms"] = [k for k in common if left[k]["points"] != right[k]["points"]
                                  and centre(left[k]) == centre(right[k])]
    changes["room_attributes"] = [
        dict(id=k, fields=fields) for k in common
        if (fields := sorted(f for f in a[k].keys() | b[k].keys() if f != "box" and a[k].get(f) != b[k].get(f)))]
    old, new = [index(v["openings"]) for v in views]
    changes["added_openings"] = sorted(new.keys() - old.keys())
    changes["removed_openings"] = sorted(old.keys() - new.keys())
    common = sorted(old.keys() & new.keys())
    changes["moved_doors"] = [dict(id=k, beforeXY=centre(old[k]), afterXY=centre(new[k]))
                              for k in common if old[k]["points"] != new[k]["points"]
                              and "window" not in (old[k]["kind"], new[k]["kind"])]
    changes["opening_kinds"] = [k for k in common if old[k]["kind"] != new[k]["kind"]]

    def connection(row):
        return sorted(row["spaces"]) if row and row["kind"] != "window" else None

    # Door IDs can change during regeneration even if the same two spaces remain linked.
    def links(openings):
        return {tuple(pair) for d in openings.values() if (pair := connection(d))}

    prior_links, current_links = links(old), links(new)
    changes["links_added"] = sorted(current_links - prior_links)
    changes["links_removed"] = sorted(prior_links - current_links)
    changes["connections"] = [dict(id=k, before=connection(old.get(k)), after=connection(new.get(k)))
                              for k in sorted(old.keys() | new.keys())
                              if connection(old.get(k)) != connection(new.get(k))]
    first, second = map(signature, views)
    changes["services_added"] = sorted((second - first).elements())
    changes["services_removed"] = sorted((first - second).elements())
    delta = comparison(*views)
    if "checks" in delta:
        changes["resolved"] = [r["before"] for r in delta["checks"] if r["status"] == "resolved"]
        changes["remaining"] = [r for r in delta["checks"] if r["status"] == "open"]
        changes["new"] = delta["new"]
    return changes, {k: delta[k] for k in ("status", "reasons", "deltaM") if k in delta}


def compare_floors(store, args):
    """Remeasure both bound floors. Only an independently published report earns a report ref."""
    from core.tools import ToolError
    from tools.ground_metrics import floor_counts
    from tools.layout_geometry.audit import fingerprint
    from tools.layout18.formal import LAYOUT_KEY, REPORT, remeasure
    from tools.reviewer.floor import build_report

    before, after = args["before"], args["after"]
    snapshot = store.describe([LAYOUT_KEY, REPORT])
    revision, current, stale = snapshot[LAYOUT_KEY]
    if stale or not current or revision != after:
        raise ToolError("stale_dependency", "Use the current valid floor as after")
    archived = store.read_revision(LAYOUT_KEY, before)
    if not archived or before >= after:
        raise ToolError("missing_revision", "Choose an earlier archived floor as before")
    floors = archived[0], current
    result = dict(before=dict(revision=before), after=dict(revision=after), status="not_comparable",
                  unverified=["geometry", "services", "journeys", "issues"])
    if any(f.get("schema_version") != 2 for f in floors):
        return result | {"reasons": ["unsupported_floor"]}
    if archived[1] or floors[0]["sources"] != current["sources"]:
        return result | {"reasons": ["changed_or_stale_sources"]}
    rows = store.describe(current["sources"])
    if any(rows[k][2] or rows[k][0] != v for k, v in current["sources"].items()):
        return result | {"reasons": ["stale_dependency"]}
    versions = {k: row[:2] for k, row in rows.items()}
    views, reports = [], {}
    prior = store.published_history(REPORT, LAYOUT_KEY, before + 1)
    for label, n, floor in zip(("before", "after"), (before, after), floors):
        def read(keys):
            return {k: (n, floor) if k == LAYOUT_KEY else versions[k] for k in keys}

        metrics = remeasure(read, floor)["layout"]
        view = build_report({"floor_revision": n}, read)
        views.append(view)
        report = prior[0] if label == "before" and prior else snapshot[REPORT][:2]
        number, saved = report
        valid = (saved and fingerprint(saved) == fingerprint(view)
                 and (label == "before" or not snapshot[REPORT][2]))
        reports[label] = number if valid else None
        geometry = {k: metrics[k] for k in ("fixed_overlap_m2", "collisions", "reachable", "area_error",
                                             "footprint_m2", "outside_m2") if k in metrics}
        result[label].update(study_revision=floor["delivery"]["study_revision"],
                             clinics=floor_counts(floor)["consultations"], rooms=len(view["rooms"]),
                             routes=len(view["routes"]), **geometry,
                             flows={k: view["metrics"][k] for k in
                                    ("staff_wait", "staff_overlap", "clean_pairs", "waste_public")})
    if views[0]["frame"] != views[1]["frame"] or views[0]["briefId"] != views[1]["briefId"]:
        return result | {"reasons": ["changed_frame_or_brief"]}
    changes, delta = floor_changes(floors, views)
    result.update(delta)
    unknown = set()
    for view in views:
        unknown.update(view["unverified"])
        unknown.update(view["not_evaluated"])
    if not reports["before"]:
        unknown.add("previous_formal_review_unverified")
    if not reports["after"]:
        unknown.add("formal_review_pending")
    if delta["status"] == "not_comparable":
        unknown.update(["journey_deltas", "issue_resolution"])
    # Front-load actual service and issue changes before the longer per-door detail.
    priority = ("services_added", "services_removed", "resolved", "new", "links_added", "links_removed")
    order = list(dict.fromkeys((*priority, *changes)))
    items = [dict(change=key, item=value) for key in order for value in changes.get(key, ())]
    affected = Counter(row["group"] for row in changes["moved_rooms"])
    offset = args.get("offset", 0)
    if offset > len(items):
        raise ToolError("invalid_input", "Offset exceeds the number of changes")
    if any((r, s) != (snapshot[k][0], snapshot[k][2])
           for k, (r, _, s) in store.describe([LAYOUT_KEY, REPORT]).items()):
        raise ToolError("stale_dependency", "Floor or report changed during comparison")
    return result | dict(review=reports, basis="independent_remeasurement", unverified=sorted(unknown),
                         moved_by_group=dict(affected), counts={k: len(v) for k, v in changes.items()},
                         items=items[offset:offset + 24],
                         offset=offset, next_offset=offset + 24 if offset + 24 < len(items) else None)
