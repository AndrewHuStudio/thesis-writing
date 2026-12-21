import unittest
from ground_fixture import sample, project
from layout_engine import solve, measure


class OpenPlan(unittest.TestCase):
    def test_counter_and_work_door_share_frontage(self):
        from layout_engine.assembly import modules
        from layout_engine.openings import common

        o = sample() | dict(secondary=[])
        ids = ["R029", "R030", "H048 H049 H050", "H043 H044 H045 H046 H047", "R027 R028 H052 H051"]
        taken = set(" ".join(ids).split())
        groups = [
            dict(name="counter", hubs=[dict(name="s" + str(i), rooms=x.split()) for i, x in enumerate(ids)])
        ]
        for g in o["groups"]:
            hubs = [h | dict(rooms=[k for k in h["rooms"] if k not in taken]) for h in g["hubs"]]
            if any(h["rooms"] for h in hubs):
                groups.append(g | dict(hubs=[h for h in hubs if h["rooms"]]))
        o.update(groups=groups, first="counter", near=[])
        b = modules(project(), o, 6, 2)["counter"]["boxes"]
        _, _, l, h = common(b["R029"], b["s0"])
        self.assertGreaterEqual(h - l, 3.12)

    def test_explicit_extra_doors(self):
        p = project()
        o = sample() | dict(entries={}, secondary=["R002", "R003", "R004"])
        f = solve(p, o, order=["0", "1", "4", "2", "3", "5"], breadth=43, link=2.8)
        for k in o["secondary"]:
            self.assertEqual({d["kind"] for d in f["doors"] if d["a"] == k}, {"staff", "public"})
        self.assertFalse(measure(p, o, f)["errors"])

    def test_shared_access_is_possible(self):
        p = project()
        o = sample() | dict(entries={}, secondary=[])
        f = solve(p, o, order=["0", "1", "4", "2", "3", "5"], breadth=43, link=2.8)
        self.assertFalse(set(f["boxes"]) & {"$vest", "$street", "$back"})
        for k, r in p["rooms"].items():
            if r["kind"] == "consultation":
                self.assertEqual(sum(k in (d["a"], d["b"]) for d in f["doors"]), 1)
        c = measure(p, o, f)
        self.assertFalse(c["errors"], c["errors"])
        self.assertEqual(c["reachable"], 69)
        self.assertTrue({"routes", "issues", "indoor"}.isdisjoint(c))
        d = next(d for d in f["doors"] if d["kind"] == "public")
        original = d["width"]
        d["width"] = 0
        self.assertTrue(any("opening" in e for e in measure(p, o, f)["errors"]))
        d["width"] = original
        f["doors"] = [d for d in f["doors"] if "R002" not in (d["a"], d["b"])]
        self.assertTrue(measure(p, o, f)["errors"])


def test_boolean_access_does_not_route_through_windows_or_staff_rooms():
    from layout_engine.accessibility import connectivity

    p = dict(
        rooms={"counter": {"kind": "registration"}},
        trips=[dict(id="t", role="patient", stops=["@", "clinic"])],
    )
    o = dict(main="B1", entries={})
    f = dict(
        kinds={"hall": "public", "far": "cross", "counter": "room", "clinic": "room"},
        doors=[
            dict(a="hall", b="@main", kind="entry"),
            dict(a="counter", b="hall", kind="window"),
            dict(a="counter", b="far", kind="staff"),
            dict(a="clinic", b="far", kind="public"),
        ],
    )
    assert connectivity(p, o, f) == ["unreachable t @main clinic"]
    p["trips"][0]["stops"] = ["@", "counter"]
    assert not connectivity(p, o, f)
    p["trips"][0]["stops"] = ["@", "clinic"]
    f["doors"].append(dict(a="hall", b="far", kind="open"))
    assert not connectivity(p, o, f)
