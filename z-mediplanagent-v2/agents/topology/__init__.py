"""Topology asks for predictions and submits its own design and review."""
from core.contracts import Role, Result
from core.data import fingerprint
from tools.inputs import ACTOR, TEXT, VERSION, array, checked, record
from tools.medigraph import PredictionError, predict, taxonomy
from tools.records import issues_for_ids, require_current
from .._commission import commission

space = record(id=TEXT, type=TEXT, level=TEXT, known=TEXT, scope=TEXT, functional_zone=TEXT)
review = record(a=TEXT, b=TEXT, reason=TEXT,
                decision={"type": "string", "enum": ["accept", "reject"]})
doors = ("door", "controlled_door")
link = record(a=TEXT, b=TEXT, reason=TEXT, actors=array(ACTOR, 0),
              kind={"type": "string", "enum": [*doors, "wall", "window", "indirect"]})
entry = record(id=TEXT, room=TEXT, actors=array(ACTOR))


def _dictionary(args, work):
    try:
        return Result({"fields": taxonomy()})
    except PredictionError as error:
        return Result(error.detail, error=str(error))


def _predict(args, work):
    problem = require_current(work, brief=args["brief_version"])
    if problem:
        return problem
    brief = work.data["brief"]
    try:
        predictions = predict(args["method"], [r["id"] for r in brief["rooms"]], args["spaces"])
    except PredictionError as error:
        return Result({"owner": "Topology", **error.detail}, error=str(error))
    predictions.update(brief_version=args["brief_version"], brief_digest=fingerprint(brief))
    return Result(predictions, publish={"predictions": predictions})


def _inspect(args, work):
    problem = require_current(work, predictions=args["predictions_version"],
                              brief=args["brief_version"])
    if problem:
        return problem
    predictions = work.data["predictions"]
    if (predictions["brief_version"] != args["brief_version"]
            or predictions["brief_digest"] != fingerprint(work.data["brief"])):
        return Result({"key": "brief"}, error="stale_version")
    return Result(predictions)


def _validate(brief, site, predictions, args):
    rooms = {row["id"]: set(row["access"]) for row in brief["rooms"]}
    edges, people = set(), set()
    for i, row in enumerate(args["links"]):
        a, b, kind = row["a"], row["b"], row["kind"]
        pair = frozenset((a, b))
        path = f"links[{i}]"
        if len(pair) != 2 or not pair <= rooms.keys() or (pair, kind) in edges:
            yield dict(path=path, code="invalid_pair", a=a, b=b)
            continue
        edges.add((pair, kind))
        actors = set(row["actors"])
        if (not actors <= rooms[a] & rooms[b] or len(actors) != len(row["actors"])
                or (kind in doors and not actors) or (kind in ("wall", "window") and actors)):
            yield dict(path=path + ".actors", code="unauthorized_passage", a=a, b=b)
        if kind in doors and actors.intersection(("patient", "staff")):
            people.add(pair)

    candidates = {frozenset((item["a"], item["b"])) for item in predictions["candidates"]}
    reviewed = set()
    for i, row in enumerate(args["reviews"]):
        pair = frozenset((row["a"], row["b"]))
        if pair not in candidates or pair in reviewed:
            yield dict(path=f"reviews[{i}]", code="unknown_or_repeated_candidate")
        elif (row["decision"] == "accept") != (pair in people):
            yield dict(path=f"reviews[{i}].decision", code="review_door_disagreement")
        reviewed.add(pair)

    required = {row["id"]: row["role"] for row in site["entrances"]}
    yield from issues_for_ids(args["entrances"], "entrances")
    actual = {row["id"] for row in args["entrances"]}
    if required.keys() != actual:
        yield dict(path="entrances", code="entrance_mismatch", required=list(required))
    for i, row in enumerate(args["entrances"]):
        actors = set(row["actors"])
        purpose = required.get(row["id"])
        if (not actors <= rooms.get(row["room"], set()) or len(actors) != len(row["actors"])
                or (purpose in ACTOR["enum"] and purpose not in actors)):
            yield dict(path=f"entrances[{i}]", code="entrance_access", room=row["room"])


def _publish(args, work):
    result = _inspect(args, work)
    if result.error:
        return result
    project = work.data.get("project")
    if not project:
        return Result({"key": "project"}, error="missing_dependency")
    brief = work.data["brief"]
    problem = require_current(work, project=brief["project_version"])
    if problem:
        return problem
    issues = list(_validate(brief, project["layout_site"], result.output, args))
    if issues:
        return Result({"owner": "Topology", "issues": issues}, error="invalid_organization")
    org = {**args, "project_version": work.versions["project"],
           "brief_digest": result.output["brief_digest"], "method": result.output["method"]}
    return Result({"links": len(org["links"]), "reviewed": len(org["reviews"]),
                   "unreviewed": len(result.output["candidates"]) - len(org["reviews"])},
                  publish={"topology": org})


role = Role("Topology", "topology.md", (
    commission,
    checked("prediction_dictionary", "查询已验指纹的 MediGraph 逐房语义词典。",
            record(), _dictionary, inputs=()),
    checked("predict_access", "按本版房号和显式语义复算全对同层人员直通建议。当前仅支持 Frequency。",
            record(brief_version=VERSION, method={"type": "string", "enum": ["Frequency", "MLP", "GCN"]},
                   spaces=array(space)), _predict, inputs=("brief",)),
    checked("read_predictions", "查阅与本版房表同源的候选、得分和样本数。",
            record(brief_version=VERSION, predictions_version=VERSION), _inspect,
            inputs=("brief", "predictions")),
    checked("publish_topology", "评议候选，提交本版组织、接面、通行授权和全部入口。未评议的建议不计作决策。",
            record(brief_version=VERSION, predictions_version=VERSION, reviews=array(review),
                   strategy=TEXT, links=array(link, 0), entrances=array(entry)), _publish,
            inputs=("project", "brief", "predictions"), history=("revision",)),
), ("project", "brief", "predictions", "revision"), ("predictions", "topology"))
