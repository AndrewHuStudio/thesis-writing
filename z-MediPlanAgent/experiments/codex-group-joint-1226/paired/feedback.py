"""Return relative face alternatives for a failed two-distributor shared clinic.
Face indices use WSEN on the first endpoint of each existing relation.
No trial placement, room order, new opening, or change to access assignments.
"""


def revise(graph, sizes, region, *, failed=None):
    members, receivers = set(region["members"]), set(region["receivers"])
    keys = members | receivers
    mandatory = [e for e in graph["relations"] if e["level"] == "must"
                 and e["a"] in keys and e["b"] in keys]
    service = [e for e in mandatory if e.get("clinical_route", {}).get("mode") == "shared"
               and e["type"] == "reachable" and e["roles"] == ["staff"]]
    pairs = {(e["clinical_route"]["waiting"], e["a"]) for e in service}
    if len(pairs) != 1:
        return None
    waiting, office = next(iter(pairs))
    if not {waiting, office} <= members or graph["nodes"][waiting]["kind"] != "waiting":
        return None
    shared, staff = {}, {}
    for e in mandatory:
        if e["type"] not in ("door", "open"):
            continue
        if set(e["roles"]) == {"patient", "staff"}:
            index = shared
        elif e["roles"] == ["staff"] and e["type"] == "door":
            index = staff
        else:
            continue
        a, b = e["a"], e["b"]
        if (a, b) in index:
            return None
        index[a, b] = index[b, a] = e

    traffic = {k for k in members if graph["nodes"][k]["kind"] == "traffic"}
    clinics = {}
    for rule in service:
        room = rule["b"]
        options = [k for k in traffic if (waiting, k) in shared and (k, room) in shared]
        if len(options) != 1 or room not in members:
            return None
        clinics.setdefault(options[0], []).append(room)
    branches = sorted(clinics)
    if len(branches) != 2:
        return None
    sources = [(work, root) for work in traffic for root in receivers
               if all((work, k) in staff for k in [office, *branches, root])]
    if len(sources) != 1:
        return None
    work, root = sources[0]
    front = [shared[waiting, k] for k in branches]
    back = [staff[work, k] for k in branches]
    trunk = staff[root, work]
    contacts = [*front, *back, trunk]
    if failed is not None:
        if (set(failed["sufficient"]) != {e["id"] for e in contacts}
                or failed["results"]["five_contacts"]["result"]["status"] != "INFEASIBLE"):
            raise ValueError("Diagnosis does not establish this five-contact conflict")

    def face(e, origin, side):
        return side if e["a"] == origin else (side + 2) % 4

    choices = []
    # Distributors have separate waiting and work ends. Work access can turn
    # either way at the trunk, or approach from the opposite side of the work aisle.
    for offset in (-1, 1, 2):
        for direction in (3, 0, 1, 2):
            faces = {e["id"]: face(e, waiting, direction) for e in front}
            faces.update({e["id"]: face(e, work, (direction + 2) % 4) for e in back})
            faces[trunk["id"]] = face(trunk, root, (direction + offset) % 4)
            if all(e.get("face") in (None, "WSEN"[faces[e["id"]]]) for e in contacts):
                choices.append(dict(faces=faces, reason="side_entry" if offset != 2 else "end_entry"))
    if not choices:
        return None
    return dict(waiting=waiting, office=office, work=work, staff_root=root,
                service=sizes[waiting].get("service"), branches=branches, clinics=clinics,
                contacts=contacts, options=choices, receiver=region["id"],
                feedback="advisory alternative; preserve the complete graph and uncommitted poses",
                diagnosis=failed["sufficient"] if failed is not None else None)
