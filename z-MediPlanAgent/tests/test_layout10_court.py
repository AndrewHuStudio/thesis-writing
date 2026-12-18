from shapely import box

from experiments.layout10.test_agent import project, schedule
from tools.layout10.search import solve


def test_deliberate_light_court_has_real_area_and_connected_passages():
    p = project(
        box(0, 0, 94, 90), box(4, 4, 90, 86), [(47, 0), (30, 90), (60, 90)], [("court", box(44, 41, 50, 49))]
    )
    plans = solve(p, schedule(2), strategy="daylight")
    around = [q for q in plans if not q["issues"] and q["metrics"]["inside"] > 48]
    assert around
    m = around[0]["metrics"]
    assert m["fixed_overlap_m2"] == 0 and m["unassigned"] < m["inside"] - 47.99
    assert m["cycles"] > 0 and m["rooms"] == 68
