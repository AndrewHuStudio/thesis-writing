"""Design intents describe adjacency, service and cost preferences; no style switch."""

import json
from copy import deepcopy
from functools import lru_cache
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from tools.layout10.location import domain
from tools.layout16.analyst import CANDIDATES
from tools.layout16.analyst import program as analyse
from tools.layout16.topology import organize

from .frame import orient


def program(raw):
    # A site-only project has no approved clinical demand. Bound the demonstration
    # to the supported vocabulary; leave all explicit orders untouched.
    if "departments" not in raw:
        project = raw.get("project") or {
            "layout_site": raw.get("layout_site", raw),
            "fixed_objects": raw.get("fixed_objects", []),
        }
        site = project["layout_site"]
        if "buildable_areas" in site:
            area = domain(project | {"layout_site": {"units": "m", **site}}).area
            if round(area / 1710) > len(CANDIDATES):
                args = {"project": project} if "boundary" in raw else raw
                c = analyse(args | {"departments": {k: 9 for k in CANDIDATES}})
                return orient(
                    c | {"inferred": True, "inference_limit": "20 departments, 9 consultations each"}
                )
    return orient(analyse(raw))


@lru_cache(maxsize=1)
def prior():
    path = ACCEPTANCE / "layout17/prior.json"
    if path.is_file():
        d = json.loads(path.read_text("utf8"))
    else:
        with ZipFile(ROOT / "../docs/layout/layout17/evidence.zip") as bundle:
            d = json.loads(bundle.read("layout17/prior.json"))
    if any(r["split"] != "train" for r in d["plans"]):
        raise ValueError("Invalid sample partition")
    return d


def zone(r):
    g, k = r["group"], r["kind"]
    if k in ("corridor", "vertical_core", "vestibule"):
        return "Z14"
    if g in ("急诊中心", "检验中心", "医学影像", "药房", "住院联系"):
        return {"急诊中心": "Z06", "检验中心": "Z03", "医学影像": "Z03", "药房": "Z05", "住院联系": "Z09"}[g]
    if k in {"hall", "service", "registration", "lobby", "toilet", "triage"}:
        return "Z01"
    if k in {"equipment_room", "building_services"}:
        return "Z13"
    if k == "treatment":
        return "Z04"
    if k in {"storage", "waste_handling", "sterile_supply"}:
        return "Z12"
    if k in {"office", "staff_support"}:
        return "Z11"
    if k in {"examination", "patient_preparation", "imaging", "laboratory"}:
        return "Z03"
    return "Z02"


def intent(c, weights=None):
    # Reuse the approved entrance contract and service pairs, discard the previous pose.
    old = organize(c, "ring")
    roots = {a["id"]: a["id"] for a in c["project"]["layout_site"]["entrance_anchors"]}
    for gate in old["entrances"]:
        if gate.get("proposed") and gate.get("shared_site_gate") in roots:
            origin = roots[gate["shared_site_gate"]]
            gate["shared_site_gate"] = origin
            roots[gate["id"]] = origin
    data = prior()
    clinical = old["clinical_order"]
    parts = {k: "Z02" for k in clinical}
    if not c["compact"]:
        parts.update(family="Z01", central="Z01")
        if c["imaging"] or c["acute"]:
            parts["west"] = "Z03" if c["imaging"] else "Z06"
        if c["lab"] or c["inpatient"] or any(t["sector"] == "support" for t in c["schedule"]):
            parts["east"] = "Z09" if c["inpatient"] else "Z03"
    prefs = {"proximity": 1.0, "concentration": 1.0, "edge": 1.0, "branch": 1.0, "garden": 1.0}
    if weights:
        if not set(weights) <= prefs.keys() or any(not 0.1 <= v <= 4 for v in weights.values()):
            raise ValueError("Weights must be in [0.1,4]")
        prefs.update(weights)
    return {
        "clinical": clinical,
        "parts": parts,
        "weights": prefs,
        "links": data["links"],
        "prior": data["quantiles"],
        "entrances": old["entrances"],
        "proposed": old["proposed"],
        "adjacency": old["adjacency"],
    }


def scheme(graph):
    return dict(form="adaptive", **deepcopy(graph))
