"""Constrain model advice to eligible pairs in the current project."""

from domain.inputs import pair_key
from integrations import ai


def suggest_topology(config, summary, program, prediction):
    forbidden = {tuple(pair) for pair in program["forbidden_connections"]}
    eligible = {tuple(pair) for pair in program["optional_connections"]} - forbidden
    aliases = {room["id"]: f"R{index}" for index, room in enumerate(program["rooms"], 1)}
    original = {alias: room_id for room_id, alias in aliases.items()}
    candidates = [{"pair": [aliases[room_id] for room_id in row["pair"]], "score": round(row["score"], 4)}
                  for row in prediction["access_scores"] if tuple(row["pair"]) in eligible]
    data = {"boundary_summary": summary,
            "rooms": [{"id": aliases[room["id"]], "type": room["type"]} for room in program["rooms"]],
            "eligible_connections": candidates}
    raw = ai.ask_json(
        config, "Return JSON only: preferred_pairs (a list of eligible two-ID pairs, highest priority first), "
        "near_entrance (a list of at most two room IDs), and note (a brief design rationale in Chinese). "
        "Do not invent hard constraints. A suggested pair must be in eligible_connections.", data)
    accepted, rejected = [], []
    pairs = raw.get("preferred_pairs")
    for pair in pairs if isinstance(pairs, list) else []:
        if (isinstance(pair, list) and len(pair) == 2 and
                all(isinstance(alias, str) and alias in original for alias in pair)):
            resolved = pair_key(*(original[item] for item in pair))
            if resolved in eligible:
                if resolved not in accepted:
                    accepted.append(resolved)
                continue
        rejected.append("A suggested pair was not explicitly permitted.")
    targets = raw.get("near_entrance")
    near = []
    for alias in targets if isinstance(targets, list) else []:
        if not isinstance(alias, str) or alias not in original or len(near) >= 2:
            rejected.append("An entrance preference was invalid or exceeded the two-room limit.")
        elif original[alias] not in near:
            near.append(original[alias])
    return {"source": "apiyi", "model": config[2], "preferred_pairs": [list(pair) for pair in accepted],
            "near_entrance": near, "rejected": rejected,
            "note": raw["note"][:300] if isinstance(raw.get("note"), str) else ""}
