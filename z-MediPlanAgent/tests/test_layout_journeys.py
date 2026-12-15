from shapely import box

from tools.layout_journeys import Walking


def test_distance_beats_door_count_without_crossing_unapproved_spaces():
    rooms = dict(
        start=box(0, 0, 20, 4),
        end=box(0, 8, 20, 12),
        far=box(0, 4, 2, 8),
        near=box(8, 4, 12, 6),
        link=box(8, 6, 12, 8),
    )

    def opening(a, b, x, y):
        return dict(
            id=a + "_" + b,
            from_id=a,
            to_id=b,
            status="valid",
            width_m=1.2,
            segment_m=[[x - 0.6, y], [x + 0.6, y]],
            midpoint_m=[x, y],
        )

    walk = Walking(
        rooms,
        [
            opening("start", "far", 1, 4),
            opening("far", "end", 1, 8),
            opening("start", "near", 10, 4),
            opening("near", "link", 10, 6),
            opening("link", "end", 10, 8),
        ],
    )
    shortest = walk.leg("start", "end", {"far", "near", "link"})
    assert shortest["route"] == ["start", "near", "link", "end"]
    assert shortest["length_m"] == 8
    reserved = walk.leg("start", "end", {"far", "near"})
    assert reserved["route"] == ["start", "far", "end"] and reserved["length_m"] > 20
    assert walk.leg("start", "end", {"near"}) is None
