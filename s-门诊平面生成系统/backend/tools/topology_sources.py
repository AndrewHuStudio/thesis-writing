"""Adapters for the released floor packet, zone program and optional local model."""

from collections import defaultdict
from copy import deepcopy

from domain.floor_draft import accept_topology_input
from domain.access_candidates import model_inventory
from domain.floor_topology import floor_checks, floor_nodes, journey_mode
from domain.inputs import DesignError
from domain.topology_graph import connection
from domain.topology_semantics import room_modes
from integrations.models import infer_access, model_source
from integrations.resources import RELATION_WEIGHTS, read_vocabulary


def floor_input(packet):
    packet = accept_topology_input(packet)
    rooms = [dict(r, count=1, schedule_count=r["count"]) for r in floor_nodes(packet) if r["kind"] == "room"]
    required_modes = defaultdict(set)
    for rule in packet["relations"]:
        for item in rule.get("items", []):
            mode = {"stretcher_route": "stretcher", "route_exclusion": "stretcher",
                    "staff_route": "staff", "public_access": "patient",
                    "separate_patient_access": "patient"}.get(item["kind"])
            if mode and item["strength"] == "required":
                for ref in item["targets"][:2] if item["kind"] == "route_exclusion" else item["targets"]:
                    required_modes[ref].add(mode)
    for task in packet["route_tasks"]:
        for path in task.get("paths", []):
            mode = journey_mode(task["name"] + " " + path["name"])
            for step in path["steps"]:
                for ref in step.get("candidate_space_ids", []):
                    required_modes[ref].add(mode)
    for r in rooms:
        r["modes"] = sorted(set(room_modes(r)) | required_modes[r["space_id"]])
    site = packet["site"]
    return dict(brief=dict(rooms=rooms, source=packet["source"]["name"]),
                cases=packet.get("case_references", []), intent=packet["project"].get("hospital_type", ""),
                site={k: v for k, v in dict(entries=site.get("entries"), redline=(site.get("redline") or {}).get("ring_m"),
                             setback=(site.get("setback") or {}).get("ring_m"),
                             boundary=(site.get("footprint") or {}).get("ring_m")).items() if v})


def adapt_request(request):
    if "input" in request:
        data = {} if request["input"] is None else deepcopy(request["input"])
        if isinstance(data, dict):
            adapt_evidence(data)
        return dict(request, input=data)
    if "packet" in request:
        return dict(request, input=floor_input(request["packet"]))
    if "floor_draft" in request:
        draft = request["floor_draft"]
        if not isinstance(draft, dict) or draft.get("schema_version") != "floor_requirements.v1":
            raise DesignError("首层草稿需要 floor_requirements.v1。")
        site = deepcopy(draft.get("site") or {})
        data = dict(brief=dict(rooms=deepcopy(draft.get("spaces") or []), status="draft",
                               source="待核对的首层清单"), site=site, cases=deepcopy(draft.get("cases") or []),
                    standards=deepcopy((draft.get("standards") or {}).get("clauses") or []))
        if site.get("pending_footprint_m"):
            site.pop("footprint", None)
        if site.get("pending_redline_m"):
            site.pop("redline", None)
        adapt_evidence(data)
        return dict(request, input=data)
    data = {k: deepcopy(request[k]) for k in ("cases", "intent", "rules", "standards", "preferences", "site")
            if request.get(k) is not None}
    if request.get("boundary"):
        data["site"] = data.get("site", {}) | {k: request[k] for k in ("boundary", "entrance_edge", "entrance_point") if k in request}
    if isinstance(request.get("brief"), str) and request["brief"].strip():
        data["brief"] = dict(text=request["brief"])
    if isinstance(request.get("brief"), dict):
        data["brief"] = request["brief"]
    if request.get("program"):
        data["brief"] = data.get("brief", {}) | request["program"]
    if request.get("history") is not None:
        data["history"] = request["history"]
    context = request.get("context") or request.get("project")
    if isinstance(context, dict) and "intent" not in data:
        intent = context.get("intent") or context.get("building_type") or context.get("hospital_type")
        if isinstance(intent, str) and intent.strip():
            data["intent"] = intent
    adapt_evidence(data)
    return dict(request, input=data)


def adapt_evidence(data):
    site = data.get("site")
    if isinstance(site, dict):
        if isinstance(site.get("setback"), dict):
            site["setback"] = site["setback"].get("ring_m")
        if isinstance(site.get("redline"), dict):
            site["redline"] = site["redline"].get("ring_m")
        if isinstance(site.get("footprint"), dict) and "boundary" not in site:
            site["boundary"] = site.pop("footprint").get("ring_m")
    cases = data.get("cases")
    if isinstance(cases, dict) and isinstance(cases.get("options"), list):
        selected = cases.get("selected") or []
        data["cases"] = [c for c in cases["options"] if not selected or c.get("id") in selected]
    if "history" in data:
        from domain.topology_input import rows
        data["cases"] = rows(data.get("cases", []), "cases") + rows(data.pop("history"), "history")


def access_evidence(rooms, enabled):
    if not enabled:
        return [], {}, "not_requested"
    if len(rooms) < 2:
        return [], {}, "已知空间不足两个"
    try:
        vocab = read_vocabulary()
        mapped, skipped = model_inventory(rooms, vocab)
        if len(mapped) < 2:
            return [], {}, "可映射到训练词表的房间不足两个"
        scores = infer_access(mapped, vocab)
        model = model_source("access_gcn", RELATION_WEIGHTS)
        model["access_gcn"].update(relation="access", types_by_id={r["id"]: r["type"] for r in mapped},
                                   unmapped_ids=skipped)
        return scores, model, "evaluated"
    except (ImportError, OSError, ValueError, RuntimeError, KeyError) as exc:
        return [], {}, f"unavailable · {exc}"


def add_floor_requirements(candidate, packet):
    by_space = defaultdict(list)
    for n in candidate["nodes"]:
        if n["kind"] == "room":
            by_space[n["space_id"]].append(n["id"])
    for rule in packet["relations"]:
        for item in rule.get("items", []):
            groups = [by_space[k] for k in item["targets"]]
            if not groups or not all(groups):
                continue
            kind = item["kind"]
            if len(groups) == 2 and kind in ("staff_door", "transfer_window") and (
                    item["scope"] == "at_least_one_pair" or all(len(g) == 1 for g in groups)):
                edge = connection(groups[0][0], groups[1][0], kind, rule["source"],
                                  modes=["staff"] if kind == "staff_door" else [])
                if edge not in candidate["edges"] and item["strength"] == "required":
                    candidate["edges"].append(edge)
    checks = floor_checks(packet, candidate["nodes"], candidate["edges"], True)
    return checks
