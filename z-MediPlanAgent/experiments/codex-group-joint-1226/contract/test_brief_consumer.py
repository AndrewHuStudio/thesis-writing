"""Run with --baseline to measure what the source reader alone guarantees."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRAPH = HERE.parents[3] / "m-MediGraph" / "experiments" / "codex-gcn-design-relations-1226"
sys.path[:0] = [str(HERE.parents[2]), str(GRAPH)]
import brief_graph as bg
from group_scope import allocate


def probes(original):
    for label, record, update in (
        ("lost waiting point", "R010", {"demand": {"count": 1, "unit": "waiting_scopes"}}),
        ("wrong units", "R010", {"demand": {"count": 2, "unit": "door"}}),
        ("wrong reference", "R010", {"source": ["P0"]}),
        ("missed clinic", "R010", {"to_ids": original["relations"][9]["to_ids"][1:]}),
        ("foreign staff", "R014", {"from_ids": ["brief:E12:1"]}),
        ("unapproved candidate", "R013", {"to_ids": ["brief:M06:1", "brief:M07:1"]}),
        ("relaxed exclusion", "R021", {"avoid_ids": ["brief:P01:1"]}),
        ("window as door", "R022", {"pedestrian": True}),
        ("inference as duty", "R014", {"priority": "必需"}),
    ):
        graph = deepcopy(original)
        item, = [r for r in graph["relations"] if r["id"] == record]
        item.update(update)
        yield label, graph
    graph = deepcopy(original)
    graph["rooms"][0]["geometry"] = "not an input"
    yield "extra coordinate field", graph


def teaching():
    return bg.read(GRAPH / "briefs" / "Topology-brief-116.json")


class ConsumerTest(unittest.TestCase):
    def test_source_integrity(self):
        from brief_consumer import verify
        original = teaching()
        expected = bg.teaching_graph()
        self.assertEqual(116, len(verify(original, expected)))
        for label, graph in probes(original):
            with self.subTest(label=label), self.assertRaises(ValueError):
                verify(graph, expected)

    def test_no_promotion_or_role_confusion(self):
        graph = teaching()
        rooms = bg.validate(graph)
        for record, change in (
            ("R010", {"from_ids": ["brief:M04:1", "brief:M04:2"]}),
            ("R014", {"from_ids": ["brief:E12:1"]}),
            ("R014", {"priority": "必需"}),
            ("R010", {"demand": {"unit": "waiting_scopes", "count": 3}}),
            ("R010", {"demand": {"unit": "doors", "count": 2}}),
            ("R014", {"demand": {"unit": "waiting_scopes", "count": None}}),
            ("R014", {"to_ids": ["brief:M01:1"]}),
        ):
            rel = deepcopy(graph["relations"])
            target, = [r for r in rel if r["id"] == record]
            target.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                allocate(rooms, rel)

    def test_symmetric_sets_preserved_unless_demand_differs(self):
        graph = teaching()
        rooms = bg.validate(graph)
        scopes, = allocate(rooms, graph["relations"])
        self.assertEqual([6, 4, 2], list(map(len, scopes["exchangeable"])))
        self.assertEqual(2, scopes["waiting_count"])
        self.assertIsNone(scopes["office_count"])
        rooms["brief:M01:1"]["signature"] = "separate test demand"
        scopes, = allocate(rooms, graph["relations"])
        self.assertEqual([5, 4, 2], list(map(len, scopes["exchangeable"])))

    def test_source_order_does_not_resolve_ties(self):
        from brief_consumer import count_options
        graph = teaching()
        scope, = allocate(bg.validate(graph), graph["relations"])
        self.assertEqual(52, len(count_options(scope)))
        graph["rooms"].reverse()
        graph["relations"].reverse()
        for rec in graph["relations"]:
            rec["from_ids"].reverse()
            rec["to_ids"].reverse()
        other, = allocate(bg.validate(graph), graph["relations"])
        self.assertEqual(count_options(scope), count_options(other))

    def test_no_window_or_wall_authorizes_personnel(self):
        from brief_consumer import teaching_decisions
        graph = teaching()
        rooms = bg.validate(graph)
        scope, = allocate(rooms, graph["relations"])
        result = teaching_decisions(graph, rooms, scope)
        self.assertEqual(4, result["staff_door"]["valid_options"])
        self.assertEqual(1, result["staff_door"]["minimum"])
        self.assertEqual([], result["staff_door"]["selected"])
        self.assertEqual({"R022", "R024"}, set(result["nonwalkable"]))
        self.assertEqual(["brief:I06:1"], result["stretcher"]["avoid"])
        self.assertEqual(12, result["public_entries"])

    def test_two_candidates_cannot_own_the_same_clinics_twice(self):
        from tools.clinical_routes import bind_routes
        from core.tools import ToolError
        graph = teaching()
        rooms = bg.validate(graph)
        scope, = allocate(rooms, graph["relations"])
        typed = {k: dict(service=r["group_id"], kind=r["semantics"]["type"]) for k, r in rooms.items()}
        brief = {"problem": {"rooms": typed}}
        rows = []
        # Each use class is a separate type probe. No instance chosen or design committed.
        for wait in scope["waiting"]:
            for team in scope["office"]:
                for cohort in scope["exchangeable"]:
                    row = dict(waiting=wait, office=team, clinics=cohort, mode="shared", level="prefer",
                               basis="R010 + R014 type check only")
                    trial = {}
                    bind_routes(trial, dict(clinical_routes=[row]), brief)
                    self.assertEqual([row], trial["clinical_routes"])
                    rows.append(row)
        self.assertEqual(12, len(rows))
        with self.assertRaises(ToolError) as error:
            bind_routes({}, dict(clinical_routes=rows), brief)
        self.assertEqual("clinical_route", error.exception.code)

    def test_290_clinical_delta_preserves_openings(self):
        from brief_consumer import decide
        record, summary = decide(290, bg.campus_graph)
        self.assertEqual(290, summary["decisions"]["room_nodes"])
        self.assertEqual(["B14:01"], summary["decisions"]["rejected_as_office"])
        self.assertEqual(40, summary["decisions"]["prefer_reachable"])
        self.assertEqual(0, summary["decisions"]["new_doors"])
        check = summary["decisions"]["clinical_witness"]
        self.assertEqual(check["control"], check["suggestions"])
        self.assertEqual([], check["suggestions"]["witnessed"])
        self.assertEqual(["N06", "N07", "N08", "N09", "N10"], check["uncovered_consultations"])
        self.assertEqual([10, 8, 8, 6, 8], [len(s["clinics"]) for s in record["scopes"]])
        self.assertTrue(all(s["waiting_count"] is None and s["office_count"] is None
                            for s in record["scopes"]))
        self.assertEqual(40, len({k for s in record["scopes"] for k in s["clinics"]}))


if __name__ == "__main__":
    if "--baseline" in sys.argv:
        for label, graph in probes(teaching()):
            try:
                bg.validate(graph)
            except ValueError as exc:
                print("reader rejected", label, str(exc))
            else:
                print("reader accepted", label)
    else:
        unittest.main(verbosity=2)
