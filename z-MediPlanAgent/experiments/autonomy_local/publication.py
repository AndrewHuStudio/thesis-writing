"""Read only the versioned campus records needed by the offline geometry experiment."""
from contextlib import closing
import json
from math import isfinite
import sqlite3

from layout_engine.validation import fingerprint
from tools import campus
from tools.access_policy import digest, require_ready, semantics


def records(database):
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")

        def current(key):
            row = db.execute(
                "SELECT p.revision,p.value,a.value,a.stale FROM project_state p "
                "JOIN artifact_revisions a USING(key,revision) WHERE p.key=?", (key,)
            ).fetchone()
            if not row or row[3] or row[1] != row[2]:
                raise ValueError(f"missing, stale or inconsistent {key}")
            return row[0], json.loads(row[1])

        version, original = current("project")
        revision, brief = current("design_brief")
        sources = db.execute(
            "SELECT source_key,source_revision FROM artifact_dependencies "
            "WHERE key='design_brief' AND revision=?", (revision,)
        ).fetchall()
        if sources != [("project", version)]:
            raise ValueError("stale design_brief dependency")
        writes = db.execute(
            "SELECT request FROM state_writes WHERE revision=? "
            "AND json_extract(request,'$[0]')='publication' "
            "AND json_extract(request,'$[1]')='design_brief'", (revision,)
        ).fetchall()
        if len(writes) != 1:
            raise ValueError("missing or ambiguous publication request")
        request = json.loads(writes[0][0])
    pin = dict(project_revision=version, revision=revision, project_sha256=fingerprint(original),
               brief_sha256=fingerprint(brief), request_sha256=fingerprint(request))
    return pin, original, brief, request


def export(database, path):
    """Pin the current publication without copying checkpoints or unrelated state."""
    pin, _, brief, _ = records(database)
    problem = brief["problem"]
    with path.open("x", encoding="utf8") as stream:
        json.dump(dict(project=problem, sha256=fingerprint(problem), publication=pin),
                  stream, ensure_ascii=False, allow_nan=False)


def audit(database, raw, p):
    if database is None:
        raise ValueError("published input needs --published-db")
    pin, original, brief, request = records(database)
    if raw.get("publication") != pin or fingerprint(p) != fingerprint(brief["problem"]):
        raise ValueError("publication changed or wrong problem")
    version, revision = pin["project_revision"], pin["revision"]
    args = request[3][1]
    if (request != ["publication", "design_brief", revision-1, ["program_ground_floor", args]]
            or args["expected_revision"] != revision-1 or args["project_revision"] != version):
        raise ValueError("publication revision or operation mismatch")
    extra = set(args) - {"project_revision", "expected_revision", "decision", "adjust",
                         "peak_hour", "dwell_minutes", "escorts", "per_person", "sharing"}
    unsupported = set(brief) - {"engine", "sources", "problem", "decision", "sharing",
                                "waiting", "prediction"}
    if extra or unsupported or "brief" in original:
        raise ValueError(f"unsupported frozen source or specialist fields: {sorted(extra | unsupported)}")
    expected = campus.publish(args, lambda keys: {"project": (version, original)}, inference=False)
    if fingerprint(expected) != fingerprint({k:v for k,v in brief.items() if k != "prediction"}):
        raise ValueError("published problem, sources, decision, sharing or waiting mismatch")
    decision = json.loads(args["decision"])
    capacity = [args[k] for k in ("peak_hour", "dwell_minutes", "escorts", "per_person")]
    if (decision.get("project") != version or decision.get("brief") != revision
            or decision.get("capacity") != capacity or decision.get("changes") != args["adjust"]):
        raise ValueError("decision revision, capacity or adjustments disagree")
    if decision.get("pending") or set(decision)-{"project","brief","basis","capacity","changes","pending"}:
        raise ValueError("pending or unsupported decision requirements")
    # Free text cannot grant new rights. Accept only explicit unchanged permissions.
    if args["sharing"].rstrip("。") not in {"沿用原委托，不新增共享或通行授权", "不新增共享或通行授权"}:
        raise ValueError("unsupported sharing or access policy")
    minima = {row["name"]:row for unit in original["units"].values() for row in unit["rows"]}
    for change in args["adjust"]:
        before = minima.get(change["name"])
        if before and any(change[k] < before[k] for k in ("count","places","area")):
            raise ValueError("reduced original programme: "+change["name"])
    rooms = {k:dict(minimum=r["area"], area=r["area"], places=r["places"],
                    source_places=r["places"]) for k,r in p["rooms"].items()}
    return dict(source="design_brief", publication=pin, original=original, request=request,
                artifact=brief, rooms=rooms, brief=p["brief"], trips=fingerprint(p["trips"]),
                scope="offline geometry only; no formal handoff; seats recorded, not arranged",
                specialist="no specialist fields published", prediction_source="design_brief")


def published_prediction(artifact, profile):
    pred = require_ready(artifact["prediction"])
    rooms = artifact["problem"]["rooms"]
    proxies = pred["proxy_ids"]
    ids = set(rooms) | set(proxies)
    nodes = pred["instances"]
    if (len(nodes) != len(ids) or {n["id"] for n in nodes} != ids
            or pred["taxonomy_version"] != profile["taxonomy"]
            or pred["input_sha256"] != digest(dict(taxonomy_version=profile["taxonomy"], spaces=nodes))):
        raise ValueError("prediction input or taxonomy mismatch")
    for n in nodes:
        k = n["id"]
        if k in rooms and n["semantics"] != semantics(profile["rooms"][k]["kind"], zone=rooms[k]["zone"]):
            raise ValueError("prediction semantics mismatch: "+k)
    for e in pred["candidates"]:
        if (e["relation"] != "access" or not isfinite(e["logit"]) or e["from_id"] == e["to_id"]
                or not {e["from_id"], e["to_id"]} <= ids):
            raise ValueError("invalid published access candidate")
    return pred
