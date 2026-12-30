"""Map proven spatial conflicts to the proposed links and the current brief."""
from core.contracts import Result
from shared.spatial.inputs import Problem, Unsupported, read
from shared.spatial.precheck import check_area, organization_conflict


def _locations(problem: Problem, conflict, measurements, origins):
    code = conflict["code"]
    if code == "minimum_exceeds_buildable":
        gap = measurements["minimum_area"] - measurements["buildable_area"]
        issue = dict(path="brief_version", code=code)
        if gap <= 999_999:
            issue["difference"] = gap
        yield issue
        return

    indices = {rid: i for i, rid in enumerate(problem.rooms)}
    if "path" in conflict:
        issue = dict(path=conflict["path"], code=code, actors=[conflict["actor"]],
                     room_indices=[indices[r] for r in conflict["rooms"]])
        if "journey" in conflict:
            issue["journey_index"] = list(problem.journeys).index(conflict["journey"])
        yield issue
        return
    if code == "room_without_entry_path":
        yield dict(path="entrances", code=code, room_indices=[indices[r] for r in conflict["rooms"]])
        return
    if code == "journey_no_door_path":
        yield dict(path="links", code=code, actors=[conflict["actor"]],
                   journey_index=list(problem.journeys).index(conflict["journey"]),
                   room_indices=[indices[conflict["a"]], indices[conflict["b"]]])
        return

    for i, link in enumerate(problem.links):
        a, b = link["a"], link["b"]
        if code == "indirect_no_path":
            if link["kind"] != "indirect" or (a, b) != (conflict["a"], conflict["b"]):
                continue
        elif link["kind"] == "indirect" or not {a, b}.issubset(conflict["rooms"]):
            continue
        path, member = origins[i] if origins is not None else (f"links[{i}]", None)
        yield dict(path=member or path + ".kind", code=code, kind=link["kind"], actors=link["actors"],
                   room_indices=[indices[a], indices[b]])


def check_organization(site, brief, org, *, single_box=True, origins=None):
    try:
        problem = read(site, brief, org)
    except Unsupported:
        # Representation limits are not proofs. Layout reports the specific unknown.
        return None
    except ValueError:
        return Result({"owner": "Topology", "issues": [dict(path="$", code="geometry_input")]},
                      error="invalid_input")

    measurements, conflict = check_area(problem)
    conflict = conflict or organization_conflict(problem, single_box=single_box)
    if not conflict:
        return None
    proof = {key: org[key] for key in ("project_version", "brief_version")}
    if "predictions_version" in org:
        proof["predictions_version"] = org["predictions_version"]
    proof.update(conflict=conflict, measurements=measurements)
    issues = list(_locations(problem, conflict, measurements, origins))
    return Result(dict(owner="Topology", issues=issues, precheck=proof), error="invalid_organization")
