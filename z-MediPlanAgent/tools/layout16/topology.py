"""Assign service faces, access roles and relationships before creating room geometry."""

from copy import deepcopy

FORMS = ("ring", "bridge", "twin", "court", "cross")


def organize(c, form):
    if form not in FORMS:
        raise ValueError("Unknown organization")
    anchors = deepcopy(c["project"]["layout_site"]["entrance_anchors"])
    names = list(c["departments"])
    special = {k for a in anchors for k in a.get("groups", [])}
    names.sort(key=lambda k: (k in special, k not in {"骨科", "老年医学科"}, -c["departments"][k]))
    if form in {"court", "twin"}:
        names.reverse()
    needs = [["registration", "waiting"], ("waiting", "consult"), ("consult", "exam")]
    if c["pharmacy"]:
        needs.extend([("counter", "dispensing"), ("dispensing", "medicine_store")])
    if c["acute"]:
        needs.extend([("urg_triage", "rescue"), ("rescue", "observe")])
    if c["acute"] and c["imaging"]:
        needs.append(("rescue", "ct"))
    if c["inpatient"]:
        needs.append(("admissions", "bed_lift"))
    if c["lab"]:
        needs.extend([("draw", "specimen"), ("specimen", "biochem")])
    if any(c["vertical"][k] for k in c["vertical"] if k != "1"):
        needs.append(("registration", "lift"))
    needs = [list(pair) for pair in needs]
    # A single curb approach may serve separate building doors. Never invent a site gate.
    proposals = []
    roles = ["staff", "logistics", "waste"] if len(names) > 1 or c["load"] >= 12 else []
    if c["acute"]:
        roles.append("emergency")
    if c["inpatient"]:
        roles.append("inpatient")
    for role in roles:
        if any(a["role"] == role or (role == "emergency" and a["role"] == "ambulance") for a in anchors):
            continue
        original = anchors[0]
        alternatives = [a for a in anchors if a["role"] != "patient"]
        if alternatives and role not in ("emergency", "inpatient"):
            original = alternatives[0]
        key = "proposed-" + role
        if any(a["id"] == key for a in anchors):
            raise ValueError("Entrance ID collision")
        anchors.append(
            {
                "id": key,
                "role": role,
                "proposed": True,
                "point": original["point"],
                "shared_site_gate": original["id"],
            }
        )
        proposals.append(key)
    if form == "cross" and len(names) >= 2:
        # Detached wings cannot share the northern service rail. Each needs a separate handoff.
        waste = next(a for a in anchors if a["role"] == "waste")
        for j, g in enumerate(names[:2] if len(names) > 2 else names[:1]):
            key = f"porch-waste-{j}"
            if any(a["id"] == key for a in anchors):
                raise ValueError("Duplicate service door")
            anchors.append(
                {
                    "id": key,
                    "role": "waste",
                    "first": g + ":rail",
                    "point": waste["point"],
                    "proposed": True,
                    "shared_site_gate": waste.get("shared_site_gate", waste["id"]),
                }
            )
            proposals.append(key)
    return {
        "form": form,
        "clinical_order": names,
        "adjacency": needs,
        "entrances": anchors,
        "proposed": proposals,
        "service_edge": "east" if form in ("bridge", "court") else "west",
        "internal": [g for i, g in enumerate(names) if (form == "twin" or (form == "bridge" and i % 2))],
        "bridge": form in {"bridge", "twin"},
        "families_at_entry": form != "twin",
    }
