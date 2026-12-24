"""Current-study proposals only. The active publication is never editable through these tools."""

from copy import deepcopy

from core.tools import ToolError, object_schema
from layout_engine.coordination import brief, readback, revise
from layout_engine.packing import Conflict
from layout_engine.relations import logical
from layout_engine.skeleton import check_program
from layout_engine.validation import geometry_id

from .group_brief import FLOOR, NAME, PAIRS, POS, STUDY, seq

TARGETS = {"type": "object", "additionalProperties": NAME}
PATCH = object_schema(
    from_study=POS,
    candidate=POS,
    work_doors=TARGETS,
    allow=PAIRS,
    forbid=PAIRS,
    entries=TARGETS,
    staff_at=NAME,
    waste_at=NAME,
    permit_restore={"type": "boolean"},
)
ACCESS = object_schema(mode={"const": "access"})
LOCAL = object_schema(
    mode={"const": "local"},
    focus=seq(NAME, 0, 60),
    rings={"type": "integer", "minimum": 0, "maximum": 2},
    radius={"type": "number", "minimum": 0.1, "maximum": 7},
    align=PAIRS,
    swap=PAIRS,
    seed={"type": "integer", "minimum": 0, "maximum": 99999},
)


REOPEN = object_schema(**LOCAL["properties"], from_study=POS, candidate=POS)
COORDINATE = object_schema(mode={"const": "coordinate"}, from_study=POS, candidate=POS)


def refine_current(p, intent, parent, control):
    from layout_engine.coordination import local_pass

    if "proof" not in parent:
        raise ToolError("stale_source", "Recompute the draft under current boundary diagnostics.")
    if control["mode"] != "coordinate":
        return revise(p, intent, parent, control)
    improved, rows = local_pass(p, intent, parent)
    history = [
        {k: r.get(k) for k in ("prior", "trace", "errors", "changes", "accepted", "before", "after")}
        for r in rows
    ]
    if improved is parent:
        return {
            "errors": ["no verified improvement within local bounds"],
            "trace": [],
            "control": control,
            "attempts": history,
        }
    return improved | {"attempts": history, "source_trial": [control["from_study"], control["candidate"]]}


def current_trial(read, sources, control):
    n, s = read([STUDY])[STUDY]
    i = control["candidate"] - 1
    if (
        not s
        or s["base"]
        or n != control["from_study"]
        or s["sources"] != sources
        or not 0 <= i < len(s["trials"])
    ):
        raise ToolError("stale_source", "Use a current unpublished trial for this organization")
    t = s["trials"][i]
    if t["errors"] or t.get("rollback"):
        raise ToolError("rejected", "Reopen a valid trial with the current intent")
    return t


def proposal(p, patch, read):
    n, s = read([STUDY])[STUDY]
    if read([FLOOR])[FLOOR][0] or not n or n != patch["from_study"] or s["base"]:
        raise ToolError("locked", "Use a current, unpublished draft.")
    if any(read([k])[k][0] != v for k, v in s["sources"].items()):
        raise ToolError("stale_source", "Draft depends on older publications")
    index = patch["candidate"] - 1
    if not 0 <= index < len(s["trials"]) or s["trials"][index]["errors"]:
        raise ToolError("draft", "Use a verified draft candidate")
    parent = deepcopy(s["trials"][index])
    old = parent.get("approved_intent", s["intent"])
    new = {
        **old,
        **{k: patch[k] for k in ("entries", "staff_at", "waste_at", "work_doors", "allow", "forbid")},
        "secondary": list(patch["work_doors"]),
    }
    if geometry_id(parent["plan"]) != parent["metrics"]["plan_id"]:
        raise ToolError("draft", "Unverified geometry")
    try:
        check_program(p, old)
        check_program(p, new)
        readback(p, old, parent)
    except Conflict as exc:
        raise ToolError("draft", str(exc)) from exc
    backup = {}
    if s.get("paired") and s.get("round"):
        root = next((t for t in s["trials"] if t.get("retained") == [1, 1] and t.get("rollback")), None)
        if not root:
            raise ToolError("lost_pair", "Missing the paired comparison draft")
        backup["original"] = root
    return new, dict(
        study=n,
        candidate=index + 1,
        trial=parent,
        intent=old,
        restore=patch["permit_restore"],
        paired=s.get("paired", False),
        round=s.get("round", 0) + 1,
        **backup,
    )


def draft_trials(p, org, controls):
    ref = org.get("reference")
    if not ref:
        raise ToolError("missing_draft", "Local changes need Topology's from_study approval.")
    t = ref["trial"]
    trials = [revise(p, org["intent"], t, c) for c in controls]
    if ref["restore"]:
        trials.append(
            t
            | {
                "rollback": True,
                "approved_intent": ref["intent"],
                "retained": [ref["study"], ref["candidate"]],
            }
        )
        if ref.get("original"):
            root = ref["original"]
            if root["plan"] == t["plan"] and root["approved_intent"] == ref["intent"]:
                trials[-1] = root
            else:
                trials.append(root)
    return trials


def paired_tools(registered, versions):
    """Control the paired experiment's sources. Leave normal commissions unaltered."""
    from dataclasses import replace

    from .group_brief import ORG, ORGANIZE, PROGRAM
    from .group_design import GENERATE, SELECT

    _, org, _ = versions[ORG]
    n, study, stale = versions[STUDY]
    if not study or not study.get("paired") or versions[FLOOR][0]:
        return
    if PROGRAM.name in registered:
        tool = registered[PROGRAM.name]
        props = tool.parameters["properties"] | {"predict": {"const": True}}
        registered[tool.name] = replace(tool, parameters=object_schema(**props))
    if ORGANIZE.name in registered and not stale:
        tool = registered[ORGANIZE.name]
        props = deepcopy(PATCH["properties"])
        props["from_study"] = {"const": n}
        props["permit_restore"] = {"const": True}
        props["candidate"] = {"enum": [i for i, t in enumerate(study["trials"], 1) if not t["errors"]]}
        choices = sorted(
            {
                tuple(pair)
                for t in study["trials"]
                if not t["errors"]
                for pair in t["proof"]["links"]["additional"]
            }
        )
        for field in ("allow", "forbid"):
            props[field] = seq(
                {"enum": [list(p) for p in choices]} if choices else PAIRS["items"], 0, len(choices)
            )
        props["work_doors"] = TARGETS | {
            "description": "Only choose second doors relevant to tasks. "
            "Use staff_face_options room ID -> one actual adjacent corridor ID. Never use a room as a target."
        }
        registered[tool.name] = replace(
            tool,
            description="Revise the verified working plan. Use actual staff_face_options "
            "to choose work_doors (room -> SECOND staff corridor). Entries is the complete public split map. "
            "Allow/forbid only extra circulation links. permit_restore=true preserves the original for comparison.",
            parameters=object_schema(**(tool.parameters["properties"] | {"intent": object_schema(**props)})),
        )
    if GENERATE.name in registered and org:
        tool = registered[GENERATE.name]
        props = tool.parameters["properties"] | {"controls": seq({"oneOf": [ACCESS, LOCAL]}, 1, 2)}
        registered[tool.name] = replace(
            tool,
            parameters=object_schema(**props),
            description="Test the current proposed access on the locked draft with controls=[{mode:access}], "
            "or change local boundaries using mode=local. Never regenerate the floor. edit_revision=0.",
        )
        if org.get("reference", {}).get("round") == 1:
            registered.pop(SELECT.name, None)


def arrivals_delta(before, after):
    common = sorted(before.keys() & after.keys())
    changed = [k for k in common if before[k]["target"] != after[k]["target"]]
    return {
        "repaired": [
            k
            for k in common
            if k not in changed and before[k]["space"] != before[k]["target"] == after[k]["space"]
        ],
        "retargeted": changed,
        "removed": sorted(before.keys() - after.keys()),
        "added": sorted(after.keys() - before.keys()),
    }


def comparison_table(study, ref):
    root = ref.get("original", ref["trial"])

    def measured(t):
        move = t["proof"]["movement"]
        return {
            "patient_m": t["usage"]["journeys"]["patient"]["mean"],
            "work_via_wait": len(move["through_wait"]),
            "waste_supply_pairs": move["shared_pairs"],
            "waste_patient_pairs": move["waste_patient_pairs"],
            "unassigned_m2": t["proof"]["boundary"]["unassigned_m2"],
        }

    baseline = measured(root)

    def row(t):
        if t["errors"]:
            return {"errors": t["errors"][:2]}
        values = measured(t)
        return {
            **values,
            "delta_vs_start": {
                k: round(v - baseline[k], 4)
                for k, v in values.items()
                if v is not None and baseline[k] is not None
            },
            "actual_entries": sorted(t["plan"]["entries"]),
            "additional": t["proof"]["links"]["additional"],
            "work_doors": t["proof"]["links"]["work"],
            "gate_change": arrivals_delta(root["plan"]["entries"], t["plan"]["entries"]),
            "split_test": t["split_comparison"],
            "restored_from": t.get("retained"),
        }

    return {"baseline": row(root), **{str(i): row(t) for i, t in enumerate(study["trials"], 1)}}


def feedback(t):
    if t["errors"]:
        return {"errors": t["errors"][:2], "solver": [r["status"] for r in t.get("trace", [])]}
    if "proof" not in t:
        return {}
    proof = t["proof"]
    bd = proof["boundary"]
    return {
        "measured": brief(t),
        "arrived_elsewhere": proof["mismatches"],
        "split_comparison": t.get("split_comparison", {}),
        "actual_gates": t["plan"]["entries"],
        "voids": [{k: v[k] for k in ("spaces", "axis_m2", "bounds")} for v in bd["voids"][:3]],
        "steps": bd["short_steps"][:6],
        "links": proof["links"],
        "work_via_wait": proof["movement"]["through_wait"],
        "staff_face_options": proof["opportunities"],
        "actual_changes": list(t.get("changes", {})),
        "restore": t.get("rollback", False),
        "common_axis": [logical(k) for k in t["plan"]["boxes"] if t["plan"]["kinds"][k] != "room"],
    }


def unserved(p, t):
    """Find concrete work stops whose sole circulation door opens onto the traversed wait."""
    plan = t["plan"]
    through = t["proof"]["movement"]["through_wait"]
    stops = {}
    for trip in p["trips"]:
        waits = through.get(trip["id"], [])
        for k in trip["stops"]:
            h = plan["access"].get(k)
            if h not in waits:
                continue
            if any(d["kind"] == "staff" and d["a"] == k and d["b"] != h for d in plan["doors"]):
                continue
            hit = stops.setdefault(
                k, {"waiting": h, "tasks": [], "faces": t["proof"]["opportunities"].get(k, [])}
            )
            if trip["id"] not in hit["tasks"]:
                hit["tasks"].append(trip["id"])
    return stops


def report(s, p):
    out = []
    for i, t in enumerate(s["trials"], 1):
        if t.get("retained") and not t.get("rollback"):
            continue
        record = feedback(t)
        if not t["errors"] and "proof" in t:
            record["dependent_stops"] = unserved(p, t)
            record["current_work_doors"] = t.get("approved_intent", s["intent"]).get("work_doors", {})
            record["source"] = t.get("retained")
        if record:
            out.append(dict(candidate=i, **record))
    return out[:4]
