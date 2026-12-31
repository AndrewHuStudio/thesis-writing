"""Independent contact graphs. No geometry or clinical templates are given to search."""
from copy import deepcopy
from random import Random
import unittest

from agents.layout.layout_engine import solve
from services.geometry.verification import verify
from test_layout_engine_constraints import contact_load


def two_routes(count, *, walls=False):
    """Each treatment space requires separate access from each authorised network."""
    site = dict(units="m", redline=[[0, 0], [180, 0], [180, 60], [0, 60]],
                buildable=[[3, 3], [177, 3], [177, 57], [3, 57]],
                entrances=[dict(id="public", role="patient", point=[0, 22]),
                           dict(id="team", role="staff", point=[180, 30])])
    rooms, journeys, links = [], [], []

    def connect(a, b, kind, actors):
        links.append(dict(a=a, b=b, kind=kind, actors=actors, reason="核对接面与权限"))

    for i in range(count):
        p, c, s = [f"{t}{i:02}" for t in "pcs"]
        for rid, use, actors in [(p, "waiting", ["patient"]), (c, "consult", ["patient", "staff"]),
                                 (s, "work", ["staff"])]:
            rooms.append(dict(id=rid, name=use, department="unit", function=use, access=actors,
                              min_area=12, max_area=16, min_side=3))
        connect(p, c, "door", ["patient"])
        connect(c, s, "controlled_door", ["staff"])
        if i:
            connect(f"p{i-1:02}", p, "door", ["patient"])
            connect(f"s{i-1:02}", s, "controlled_door", ["staff"])
            if walls:
                connect(f"c{i-1:02}", c, "wall", [])
        journeys.extend([dict(id=f"visit{i}", actor="patient", stops=["p00", c]),
                         dict(id=f"staff{i}", actor="staff", stops=[f"s{count-1:02}", c])])
    entries = [dict(id="public", room="p00", actors=["patient"]),
               dict(id="team", room=f"s{count-1:02}", actors=["staff"])]
    return dict(site=site, brief=dict(rooms=rooms, journeys=journeys),
                topology=dict(links=links, entrances=entries))


def relabel(args, seed):
    rooms = args["brief"]["rooms"]
    ids = [r["id"] for r in rooms]
    new = list(ids)
    if seed == "reverse":
        new.reverse()
    elif seed is not None:
        Random(seed).shuffle(new)
    labels = dict(zip(ids, new))
    for room in rooms:
        room["id"] = labels[room["id"]]
    for trip in args["brief"]["journeys"]:
        trip["stops"] = [labels[rid] for rid in trip["stops"]]
    for link in args["topology"]["links"]:
        link.update(a=labels[link["a"]], b=labels[link["b"]])
    for entry in args["topology"]["entrances"]:
        entry["room"] = labels[entry["room"]]
    return labels


class Frontier(unittest.TestCase):
    def checked(self, args):
        prior = deepcopy(args)
        result = solve(**args)
        self.assertEqual(args, prior)
        self.assertEqual(result["status"], "feasible", result["measurements"])
        self.assertLessEqual(result["measurements"]["attempts"], 6000)
        self.assertLessEqual(result["measurements"]["work"], result["measurements"]["work_limit"])
        candidate, = result["candidates"]
        proof = verify(candidate=candidate, **args)
        self.assertEqual(proof, candidate["receipt"])
        self.assertEqual(len(proof["checks"]), 9)
        self.assertTrue(all(proof["checks"].values()))
        return {r["id"]: r["bounds"] for r in candidate["geometry"]["rooms"]}

    def test_two_networks_do_not_lose_a_solution_after_renaming(self):
        for count in (2, 4, 8):
            for walls in (False, True):
                original = self.checked(two_routes(count, walls=walls))
                for seed in ("reverse", 0, 1, 2, 3, 4):
                    with self.subTest(count=count, walls=walls, seed=seed):
                        args = two_routes(count, walls=walls)
                        mapping = relabel(args, seed)
                        actual = self.checked(args)
                        self.assertEqual({r: actual[mapping[r]] for r in mapping}, original)

    def test_rotated_approaches_and_unequal_areas_still_reach_geometry(self):
        args = two_routes(4)
        for ring in ("redline", "buildable"):
            for point in args["site"][ring]:
                point.reverse()
        for entry in args["site"]["entrances"]:
            entry["point"].reverse()
        args["brief"]["rooms"][0].update(min_area=17, max_area=20)
        bounds = self.checked(args)
        x, y, right, top = bounds["p00"]
        self.assertGreaterEqual((right-x) * (top-y), 17)

    def test_cyclic_network_above_one_hundred_reaches_search(self):
        for walls in (False, True):
            with self.subTest(walls=walls):
                self.assertEqual(len(self.checked(two_routes(40, walls=walls))), 120)

    def test_hundred_room_fork_keeps_full_contact_set(self):
        example = contact_load(100, fork=True)
        self.assertEqual(len(self.checked(example)), 100)

    def test_cumulative_geometry_work_exhaustion_stays_unknown(self):
        from unittest.mock import patch
        # Three rooms fit one descent (1 + 4 + 9), but not repeated failed builds.
        args = contact_load(3)
        args["site"]["column_grid"] = {"column_size": 4}
        with patch("agents.layout.layout_engine.search.WORK_LIMIT", 14):
            result = solve(**args)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["conflicts"][0]["code"], "room_budget")
        self.assertTrue(result["measurements"]["work_exhausted"])
        self.assertLessEqual(result["measurements"]["work"], 14)
