"""Professional citations are local content addresses, never paths or model-supplied quotations."""
from core.contracts import Result
from core.data import Denied, require
from core.schema import TEXT, POSITIVE, array, checked, record
from shared.knowledge import REFERENCE, excerpt, read_many, search

identifier = {"type": "string", "pattern": "^" + REFERENCE + "$"}
units = {"count": "间", "min_area": "m²", "min_side": "m"}
decision = record(
    evidence_id=identifier, decision={"enum": ["apply", "reject", "pending", "conflict"]},
    condition=TEXT, field={"enum": [*units, "journey", "assumption"]}, reason=TEXT,
    room_ids=array(TEXT), journey_id=TEXT, value=POSITIVE, unit=TEXT, calculation=TEXT,
    optional=("room_ids", "journey_id", "value", "unit", "calculation"))


def _search(args, work):
    require(work.evidence, "evidence_denied")
    hits = search(args["query"], permitted=work.evidence)
    return Result(dict(status="found" if hits else "no_match", hits=hits))


def _read(args, work):
    key = args["id"]
    require(key in work.evidence, "evidence_denied")
    row = read_many([key])[key]
    return Result({"evidence": excerpt(row)})


knowledge_tools = (
    checked("search_knowledge", "在获准的本地资料中按空格分隔的关键词交集或条号检索。返回定位，不代作结论。",
            record(query=TEXT | {"maxLength": 120}), _search, inputs=("project",)),
    checked("read_evidence", "按检索返回的 id 核验原件版本并读单段转录。页码为 PDF 物理页，非效力证明。",
            record(id=identifier), _read, inputs=("project",)),
)


def references(work, draft):
    """Only a prior native read or an unchanged saved decision can supply an ID."""
    items = draft["basis"].get("decisions", [])
    if not items:
        return {}
    prior = work.data.get("draft", {}).get("basis", {}).get("decisions", [])
    keys = {item["evidence_id"] for item in items}
    if not keys.issubset(work.evidence):
        raise Denied("evidence_denied")
    for row in items:
        if row not in prior and row["evidence_id"] not in work.consulted:
            raise Denied("evidence_unread")
    active = read_many(keys)
    return {key: {k: item[k] for k in ("version", "page", "title", "scope", "edition", "transcription")}
            for key, item in active.items()}


def check(work, draft, journeys=None):
    def refuse(index):
        return Result({"owner": "Analyst", "issues": [
            dict(path=f"basis.decisions[{index}].evidence_id", code="missing_evidence")]},
                      error="unbalanced_program")

    try:
        sources = references(work, draft)
    except (Denied, OSError, ValueError, KeyError, TypeError):
        return refuse(0)
    rooms = {room["id"]: room for room in draft["rooms"]}
    if journeys is not None and sources != draft.get("audit", {}).get("evidence", {}):
        return refuse(0)
    for i, item in enumerate(draft["basis"].get("decisions", [])):
        if item["decision"] in ("pending", "conflict") and journeys is not None:
            return refuse(i)
        if item["decision"] != "apply":
            continue
        field = item["field"]
        ids = item.get("room_ids", [])
        if (field != "journey" and len(set(ids)) != len(ids)) or any(r not in rooms for r in ids):
            return refuse(i)
        if field in units:
            if (not ids or item.get("unit") != units[field] or "value" not in item
                    or not item.get("calculation")):
                return refuse(i)
            if field == "count":
                if len(ids) != item["value"]:
                    return refuse(i)
            elif any(rooms[r].get(field, 0) < item["value"] for r in ids):
                return refuse(i)
        elif field == "journey":
            if not item.get("journey_id") or not ids:
                return refuse(i)
            if journeys is not None:
                stops = iter(next((t["stops"] for t in journeys if t["id"] == item["journey_id"]), []))
                if not all(r in stops for r in ids):
                    return refuse(i)
        elif not item.get("calculation") or not item.get("unit") or "value" not in item:
            return refuse(i)
    return sources
