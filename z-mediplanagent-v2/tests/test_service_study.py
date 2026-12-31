"""Counterexamples for the offline Topology / Layout study."""
import unittest

from agents.layout.layout_engine.field import read_bound
from agents.topology.contacts import realize
from services.geometry.circulation import routes
from test_layout_regions import problem_for


def sample():
    data = problem_for("", count=6)
    data["topology"].update(links=[], waiting_services=[dict(room="3", serves=["4"])])
    data["brief"]["journeys"][0]["stops"] = ["0", "3", "4"]
    args = data["brief"], data["topology"], ("0", "1", "2")
    contacts = [("0", "1", 5000), ("1", "2", 4000), ("0", "2", 3000),
                ("0", "3", 4000), ("3", "4", 3600), ("2", "4", 3500), ("1", "5", 3200)]
    return data, args, contacts


class ServiceStudy(unittest.TestCase):
    def test_serve_on_real_face_and_keep_a_return_path_without_forcing_every_door(self):
        data, args, faces = sample()
        p, _ = read_bound(data["site"], *args[:2])
        old = realize(*args, faces)
        self.assertEqual(routes(p, old["links"], p.entries)[0]["visit"], ["0", "3", "0", "2", "4"])
        from agents.topology.service_study import service_plan
        proposal = service_plan(p, args[0], args[2]).realize(*args, faces)
        path, _, error = routes(p, proposal["links"], p.entries)
        self.assertIsNone(error)
        self.assertEqual(path["visit"], ["0", "3", "4"])
        self.assertLess(len(proposal["links"]), len(old["links"]))
        self.assertEqual(data["topology"]["links"], [])

    def test_window_and_avoidance_survive_a_high_rank_and_missing_wall(self):
        data, args, faces = sample()
        window = dict(a="3", b="4", kind="window", actors=[], reason="仅作传递")
        args[1]["links"].append(window)
        args[1]["journey_routes"] = [dict(journey="visit", avoid=["1"])]
        from agents.topology.service_study import service_plan
        p, _ = read_bound(data["site"], *args[:2])
        plan = service_plan(p, args[0], args[2], predictions=[
            dict(a="4", b="3", score=99), dict(a="5", b="4", score=90)])
        proposal = plan.realize(*args, faces)
        self.assertIn(window, proposal["links"])
        path, _, error = routes(p, proposal["links"], p.entries)
        self.assertIsNone(error)
        self.assertEqual(path["visit"], ["0", "3", "0", "2", "4"])
        self.assertFalse(any({e["a"], e["b"]} == {"4","5"} for e in proposal["links"]))

    def test_prediction_only_breaks_eligible_face_tie(self):
        data, args, faces = sample()
        p, _ = read_bound(data["site"], *args[:2])
        faces.append(("2", "5", 3200))
        from agents.topology.service_study import service_plan
        for carrier in ("1", "2"):
            plan = service_plan(p, args[0], args[2], predictions=[dict(a="5", b=carrier, score=-3)])
            links = plan.realize(*args, faces)["links"]
            self.assertIn({carrier, "5"}, [{e["a"], e["b"]} for e in links])

    def test_dirty_journey_never_opens_public_corridor_to_waste(self):
        data, args, faces = sample()
        for key in (4, 5):
            args[0]["rooms"][key]["access"].append("dirty")
        args[0]["journeys"].append(dict(id="w", actor="dirty", stops=["4", "5"]))
        p, _ = read_bound(data["site"], *args[:2])
        from agents.topology.service_study import service_plan
        plan = service_plan(p, args[0], args[2])
        self.assertIsNotNone(routes(p, plan.realize(*args, faces)["links"], p.entries)[2])
        links = plan.realize(*args, faces + [("4", "5", 3400)])["links"]
        self.assertEqual([(e["kind"], e["actors"]) for e in links if "dirty" in e["actors"]],
                         [("controlled_door", ["dirty"])])

    def test_group_instruction_reaches_coordinates_under_the_same_frame(self):
        from agents.layout.layout_engine.field import allocate
        from agents.topology.service_study import service_plan
        from services.geometry.verification import verify

        data = problem_for("", count=10, minimum=5, maximum=52, size=24)
        data["site"]["column_grid"] = dict(max_span=8.4, column_size=0.35)
        data["topology"]["links"] = []
        carriers = ["0", "7"]
        for row in data["brief"]["rooms"]:
            row.update(min_side=1.65)
            if row["id"] in carriers:
                row.update(min_area=20, max_area=220)
        coords = []
        for target in ("4", "5"):
            brief, intent = data["brief"], data["topology"]
            intent["waiting_services"] = [dict(room="3", serves=[target])]
            brief["journeys"][0]["stops"] = ["0", "3", target]
            p, _ = read_bound(data["site"], brief, intent)
            plan = service_plan(p, brief, carriers)
            result = allocate(site=data["site"], brief=brief, organization=intent, connectors=carriers,
                              target_m2=310, pitches=[([7200,7800],[7800,7200])],
                              dimensions={r:[3500,4200] for r in p.rooms}, propose=plan.realize,
                              guidance=plan, compose_envelope=True)
            self.assertEqual(result["status"], "feasible", result["trials"])
            c, = result["candidates"]
            verify(candidate=c, site=data["site"], brief=brief, topology=result["topology"])
            self.assertGreater(result["trials"][-1]["planned_route_cells"], 0)
            self.assertEqual(result["measurements"]["waiting_paths"]["3"][target][-1], target)
            coords.append({row["id"]: row["polygon"] for row in c["geometry"]["rooms"]})
        self.assertNotEqual(coords[0]["4"], coords[1]["4"])

    def test_work_trip_does_not_invent_a_door_between_program_rooms(self):
        data, args, faces = sample()
        for row in args[0]["rooms"]:
            row["access"].append("staff")
        args[1]["entrances"][0]["actors"].append("staff")
        args[0]["journeys"].append(dict(id="work", actor="staff", stops=["4", "5"]))
        from agents.topology.service_study import service_plan
        p, _ = read_bound(data["site"], *args[:2])
        plan = service_plan(p, args[0], args[2])
        links = plan.realize(*args, faces + [("4", "5", 4500)])["links"]
        self.assertFalse(any({e["a"],e["b"]} == {"4","5"} for e in links))
        self.assertIsNone(routes(p, links, p.entries)[2])

    def test_a_restricted_branch_cannot_take_the_only_patient_route(self):
        from agents.layout.layout_engine.service_field import route_claims
        data, args, faces = sample()
        args[0]["rooms"][1]["access"] = ["staff"]
        p, _ = read_bound(data["site"], *args[:2])
        # The travel line passes in front of the room doors, not through their walls.
        cells = {(i, 1) for i in range(6)} | {(3,2)}
        owners = {"3":{(4,0)}, "4":{(5,0)}, "5":{(3,3)}}
        seeds = {"0":(0,1), "1":(3,2), "2":(5,1)}
        claims = route_claims(p, cells, owners, seeds, lambda p:p)
        self.assertIn("1",claims[(3,1)])
        self.assertNotIn("0",claims[(3,1)])

    def test_a_clinic_is_not_a_shortcut_to_its_own_waiting_room(self):
        data, args, _ = sample()
        for row in args[0]["rooms"]:
            row["access"].append("staff")
        args[1]["entrances"][0]["actors"].append("staff")
        p, _ = read_bound(data["site"], *args[:2])
        from agents.topology.service_study import service_plan
        plan = service_plan(p, args[0], args[2])
        # The wider door from 0 to 4 would make the shortest path go 0,4,3,4.
        faces = [("0","1",3000), ("1","2",3000), ("2","3",3000), ("0","4",4800),
                 ("2","4",3000), ("3","4",3500), ("1","5",2000)]
        links = plan.realize(*args, faces)["links"]
        paths, _, issue = routes(p, links, p.entries)
        self.assertIsNone(issue)
        self.assertEqual(paths["visit"], ["0","1","2","3","4"])

    def test_shared_service_contact_beats_unrelated_arrival_with_a_higher_logit(self):
        data, args, faces = sample()
        args[0]["journeys"].append(dict(id="exam", actor="patient", stops=["4", "5"]))
        p, _ = read_bound(data["site"], *args[:2])
        from agents.topology.service_study import service_plan
        plan = service_plan(p, args[0], args[2], predictions=[dict(a="0",b="5",score=20)])
        links = plan.realize(*args, faces + [("0","5",5000), ("2","5",2400)])["links"]
        paths, _, issue = routes(p, links, p.entries)
        self.assertIsNone(issue)
        self.assertEqual(paths["exam"], ["4","2","5"])

    def test_interchangeable_branch_scores_do_not_pull_a_room_to_every_branch(self):
        from agents.layout.layout_engine.service_field import placement_cost
        from agents.topology.service_study import service_plan
        data, args, _ = sample()
        p, _ = read_bound(data["site"], *args[:2])
        plan = service_plan(p, args[0], args[2], predictions=[
            dict(a="5", b=k, score=3) for k in ("0","2")])
        free = {(x,0) for x in range(11)}
        cost = placement_cost(plan,"5",{"0":(0,0),"2":(10,0)},{},{},free,set(),1)
        self.assertLess(cost({(1,0)}, {(0,0),(2,0)}), cost({(5,0)}, {(4,0),(6,0)}))

    def test_reallocates_an_adjacent_bay_without_moving_an_entrance_or_stealing_minimum(self):
        from agents.layout.layout_engine.service_field import rebalance
        data = problem_for("", count=3, minimum=4, maximum=28)
        data["brief"]["rooms"][0]["min_area"] = 8
        p, _ = read_bound(data["site"], data["brief"], data["topology"])
        boxes = {(i,0):(2000*i,0,2000*(i+1),2000) for i in range(4)}
        patches = {"0":{(0,0)}, "1":{(1,0),(2,0)}, "2":{(3,0)}}
        rebalance(p, patches, boxes, {"0":(0,0),"1":(2,0)}, {}, lambda x:x)
        self.assertEqual(patches,{"0":{(0,0),(1,0)}, "1":{(2,0)}, "2":{(3,0)}})
        patches["0"].remove((1,0))
        patches["1"].add((1,0))
        rebalance(p, patches, boxes, {"0":(0,0),"1":(1,0)}, {}, lambda x:x)
        self.assertEqual(patches["0"], {(0,0)})

    def test_waiting_cannot_send_unlisted_patients_through_another_clinic(self):
        data, args, _ = sample()
        args[1]["waiting_services"][0]["serves"].append("5")
        for row in args[0]["rooms"]:
            row["access"].append("staff")
        args[1]["entrances"][0]["actors"].append("staff")
        from agents.topology.service_study import service_plan
        faces = [("0","1",3000), ("1","2",3500), ("0","3",3000), ("2","4",3500),
                 ("3","4",3000), ("2","5",3000)]
        # Force a longer legal public route so the naive shortest path shortcuts via 4.
        other = dict(id="6", name="通道", function="通道", department="诊疗", min_side=3,
                     min_area=9, max_area=27, access=["patient","staff"], positions=0)
        args[0]["rooms"].append(other)
        p, _ = read_bound(data["site"], *args[:2])
        carriers = (*args[2], "6")
        faces[1:2] = [("1","6",3000),("6","2",3000)]
        plan = service_plan(p, args[0], carriers)
        links = plan.realize(args[0],args[1],carriers,faces)["links"]
        _, wait, error = routes(p,links,p.entries)
        self.assertIsNone(error)
        self.assertNotIn("4", wait.paths["3"]["5"])

    def test_patient_room_with_staff_only_access_returns_for_redesign(self):
        data, args, faces = sample()
        for row in args[0]["rooms"]:
            row["access"].append("staff")
        args[1]["entrances"][0]["actors"].append("staff")
        args[0]["rooms"][1]["access"] = ["staff"]
        p, _ = read_bound(data["site"], *args[:2])
        from agents.topology.service_study import service_plan
        plan = service_plan(p, args[0], args[2])
        with self.assertRaisesRegex(ValueError, "patient_frontage"):
            plan.realize(*args, faces)

    def test_patient_reach_protects_unnamed_destinations_as_well_as_journeys(self):
        from agents.layout.layout_engine.service_field import route_claims
        data, args, _ = sample()
        args[0]["rooms"][1]["access"] = ["staff"]
        p, _ = read_bound(data["site"], *args[:2])
        cells = {(i,1) for i in range(8)} | {(4,2)}
        owners = {"3":{(2,0)}, "4":{(3,0)}, "5":{(7,0)}}
        seeds = {"0":(0,1), "1":(4,2), "2":(5,1)}
        claims = route_claims(p, cells, owners, seeds, lambda q:q)
        self.assertIn("1",claims[(7,1)])
