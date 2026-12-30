"""The app owns journal identity and freshness. Replay the exact selected witness here."""
from core.data import encode, fingerprint, require
from shared.geometry import verify

REVIEWS = {
    "structure_and_spans": "结构与跨度",
    "opening_dimensions_and_clearances": "开口尺寸与净空",
    "turning_and_equipment_access": "转弯与设备通行",
    "professional_code_review": "规范与专业审查",
    "gross_area_review": "建筑面积复核",
    "outdoor_use_review": "室外功能与使用条件复核",
    "circulation_review": "分流与服务范围复核",
}


def verified(problem, candidate, saved):
    result = verify(problem, candidate)
    require(not result.error, "verification_failed")
    receipt = result.output
    require(encode(saved) == encode(candidate["receipt"]) == encode(receipt)
            and receipt["candidate_id"] == candidate["id"]
            and receipt["input_digest"] == fingerprint(problem)
            and receipt["geometry_digest"] == fingerprint(candidate["geometry"]),
            "receipt_mismatch")
    require(type(receipt["pending"]) is list and set(receipt["pending"]) <= REVIEWS.keys(),
            "unresolved_review")
    return receipt


def review(record):
    selection = record["selection"]
    for key in (record["job_id"], selection.get("task_id"), selection.get("layout_task")):
        require(type(key) is str and key.strip(), "missing_task")
    require(selection.get("status") in ("pending_review", "selected")
            and selection.get("blocked", False) is False
            and selection.get("completed") is False, "not_selected")
    require(type(record["slot"]) is int and record["slot"] >= 0, "invalid_slot")
    versions = record["versions"]
    for key in ("project", "brief", "topology", "layout", "selection"):
        require(type(versions.get(key)) is int and versions[key] > 0, "missing_version")
    brief, topology = record["brief"], record["topology"]
    for item, key in ((brief, "project"), (topology, "project"), (topology, "brief"),
                      (selection, "layout")):
        version = item.get(key + "_version")
        require(type(version) is int and version == versions[key], "stale_version")
    require(topology.get("brief_digest") == fingerprint(brief), "wrong_brief")
    candidate = record["candidate"]
    require(selection["candidate_id"] == candidate["id"], "candidate_mismatch")
    problem = dict(site=record["project"]["layout_site"], brief=brief, topology=topology)
    receipt = verified(problem, candidate, selection["receipt"])
    pending = receipt["pending"]
    require(selection["pending"] == pending and
            selection["status"] == ("pending_review" if pending else "selected"),
            "pending_mismatch")
    return receipt
