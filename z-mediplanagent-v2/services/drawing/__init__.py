"""Draw an already reviewed candidate without opening a task journal."""
from services.geometry.inputs import digest, require
from .sheet import render


def draw(brief, candidate):
    """The caller must review against the current site, brief and topology first."""
    geometry = candidate["geometry"]
    receipt = candidate["receipt"]
    require(receipt["geometry_digest"] == digest(geometry), "geometry_changed")
    require(candidate["id"] == receipt["candidate_id"] == digest(
        [receipt["input_digest"], receipt["geometry_digest"]]
    ), "wrong_candidate")
    require(receipt["checks"] and all(v is True for v in receipt["checks"].values()), "checks")
    require({r["id"] for r in brief["rooms"]} == {r["id"] for r in geometry["rooms"]}, "room_set")
    return render(brief, geometry, receipt, [])
