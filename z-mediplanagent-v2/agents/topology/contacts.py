"""Offline organization proposal on a current set of possible wall contacts."""
from copy import deepcopy


def realize(brief, intent, carriers, contacts):
    """Preserve every required link. No proposed door expands a room's allowed actors."""
    org = deepcopy(intent)
    rooms = {r["id"]:r for r in brief["rooms"]}
    shared = set(carriers)
    required = {frozenset((e["a"],e["b"])) for e in org["links"] if e["kind"] != "indirect"}
    sides = {k:[] for k in rooms}

    def connect(a,b):
        pair = frozenset((a,b))
        if pair in required:
            return
        actors = sorted(set(rooms[a]["access"]) & set(rooms[b]["access"]) & {"patient","staff"})
        if not actors:
            raise ValueError("contact_access")
        org["links"].append(dict(a=a,b=b,kind="door" if "patient" in actors else "controlled_door",
                                 actors=actors,reason="本次共享交通接面"))
        required.add(pair)

    for a,b,length in contacts:
        if a in shared and b in shared:
            connect(a,b)
        elif (a in shared) != (b in shared):
            key,spine = (b,a) if a in shared else (a,b)
            if set(rooms[key]["access"]) & set(rooms[spine]["access"]) & {"patient","staff"}:
                sides[key].append((spine,length))
    for key in rooms:
        if key in shared:
            continue
        if not sides[key]:
            raise ValueError("no_service_face")
        carrier,_ = max(sides[key],key=lambda item:(
            rooms[item[0]]["department"]==rooms[key]["department"],item[1]))
        connect(key,carrier)
    return org
