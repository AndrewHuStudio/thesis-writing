"""Send only room identities and pre-design semantics from the archived teaching brief to V2."""
from hashlib import sha256
import json
from pathlib import Path
import sys

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
from services.medigraph import FIELDS, PREFERRED, predict

BRIEF = V2.parent / "m-MediGraph/experiments/codex-gcn-design-relations-1226/briefs/Topology-brief-116.json"
DIGEST = "09219a8f440cd5c72e325508a9d0c8cc2f795700464e51dc61ba47bfcc41edf5"


def predict_rooms(rooms):
    spaces = []
    for row in rooms:
        semantics = row["semantics"]
        if not semantics or any(not semantics.get(field) for field in FIELDS):
            raise ValueError("missing room semantics")
        spaces.append({"id": row["id"], **{key: semantics[key] for key in FIELDS}})
    return predict("MLP", [space["id"] for space in spaces], spaces)


def main():
    raw = BRIEF.read_bytes()
    if sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != DIGEST:
        raise ValueError("archived teaching brief changed")
    rooms = json.loads(raw)["rooms"]
    if PREFERRED != "MLP" or len(rooms) != 116:
        raise ValueError("unexpected model or source")
    result = predict_rooms(rooms)
    if (result["method"] != "MLP" or result["epoch"] != 3 or result["scored_pairs"] != 6670
            or result["budget"] != len(result["candidates"]) or result["budget"] != 116):
        raise ValueError("unexpected frozen result")
    summary = {key: result[key] for key in ("method", "epoch", "scored_pairs", "budget", "relation",
                                           "score_meaning", "run_sha256", "checkpoint_sha256")}
    print(json.dumps(dict(brief_sha256=DIGEST, rooms=len(rooms), **summary), indent=2))


if __name__ == "__main__":
    main()
