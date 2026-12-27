"""Join documented waiting and team scopes, before any room pairing."""
from collections import defaultdict


def allocate(rooms, relations):
    """Keep alternatives. Consumers decide whether to bind a role or defer."""
    scopes = {}
    touched = defaultdict(list)
    seen = set()
    for row in relations:
        ref = row["id"]
        if not ref or ref in seen:
            raise ValueError(f"duplicate relation {ref}")
        seen.add(ref)
        for side in ("from_ids", "to_ids", "avoid_ids"):
            for key in row.get(side, []):
                touched[key].append((ref, side))
        action = row["action"]
        if action not in ("waiting_scope", "staff_team"):
            continue
        src, dst = row["from_ids"], row["to_ids"]
        keys = src + dst
        first = "waiting" if action == "waiting_scope" else "staff"
        if (not src or not dst or len(keys) != len(set(keys)) or not set(keys) <= rooms.keys()
                or any(rooms[k]["role"] != first for k in src)
                or any(rooms[k]["role"] != "consultation" for k in dst)
                or len({rooms[k]["group_id"] for k in keys}) != 1):
            raise ValueError(f"{ref}: scope endpoints or service")
        if (not row["source"] or row["status"] not in ("brief", "proposal")
                or row["priority"] not in ("必需", "建议")
                or row["status"] == "proposal" and row["priority"] != "建议"):
            raise ValueError(f"{ref}: unsupported obligation")
        unit = "waiting_scopes" if action == "waiting_scope" else "staff_scope"
        if row["demand"]["unit"] not in (unit, "service_scope"):
            raise ValueError(f"{ref}: incompatible scope units")
        count = row["demand"]["count"]
        if count is not None and (type(count) is not int or not 1 <= count <= len(src)):
            raise ValueError(f"{ref}: scope count")
        bucket = scopes.setdefault(frozenset(dst), {})
        if action in bucket:
            raise ValueError(f"{ref}: duplicate scope")
        bucket[action] = row

    allocated, used = [], set()
    for targets, bucket in scopes.items():
        if targets & used or bucket.keys() != {"waiting_scope", "staff_team"}:
            raise ValueError(f"overlap or incomplete service: {sorted(targets)}")
        used.update(targets)
        waiting, office = bucket["waiting_scope"], bucket["staff_team"]
        clinics = [k for k in rooms if k in targets]
        groups = defaultdict(list)
        for k in clinics:
            r = rooms[k]
            groups[r["name"], r.get("signature"), tuple(touched[k])].append(k)
        allocated.append(dict(
            service=rooms[clinics[0]]["group_id"], clinics=clinics,
            waiting=list(waiting["from_ids"]), office=list(office["from_ids"]),
            exchangeable=[ids for ids in groups.values() if len(ids) > 1],
            basis=[waiting["id"], office["id"]],
            waiting_count=waiting["demand"]["count"], office_count=office["demand"]["count"],
        ))
    return allocated
