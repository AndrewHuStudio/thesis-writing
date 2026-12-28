import unittest
from copy import deepcopy

from core.contracts import Work
from agents.analyst import role


def invoke(name, args, work):
    tool = next(t for t in role.tools if t.name == name)
    return tool.run(args, work)


def program():
    return {
        "project_version": 3,
        "basis": {"source": "离线算例", "first_peak": 8, "daily": 64,
                  "departments": [{"department": "诊疗", "source": "工时假设",
                                   "first_peak": 8, "daily": 64, "minutes": 15,
                                   "other_peak": 0, "hours": 8}]},
        "rooms": [{"id": "r", "name": "诊室", "department": "诊疗", "function": "接诊",
                   "min_area": 14, "max_area": 22, "positions": 2, "access": ["patient", "staff"]},
                  {"id": "l", "name": "候诊", "department": "公共", "function": "等候",
                   "min_area": 20, "max_area": 40, "positions": 0, "access": ["patient"]}],
        "assumptions": ["每工位每小时接诊四人"]
    }


class Program(unittest.TestCase):
    def setUp(self):
        self.data = {"project": {"commission": "门诊应提供接诊、等候。", "layout_site": {"units": "m"}}}
        self.work = Work(role.name, "unit", "核算", role.reads, role.writes,
                         self.data, {"project": 3})
        self.args = program()

    def test_stale_or_short_draft_never_publishes(self):
        self.args["project_version"] = 2
        self.assertEqual(invoke("audit_program", self.args, self.work).error, "stale_version")
        self.args["project_version"] = 3
        self.args["rooms"][0]["positions"] = 1
        before = deepcopy(self.args)
        response = invoke("audit_program", self.args, self.work)
        self.assertEqual(self.args, before)
        self.assertFalse(response.publish)
        self.assertEqual(response.output["issues"][0]["shortfall"], 4)

    def test_bad_room_and_missing_basis_located(self):
        self.args["rooms"][1]["id"] = "r"
        del self.args["basis"]["departments"][0]["minutes"]
        response = invoke("audit_program", self.args, self.work)
        self.assertFalse(response.publish)
        self.assertTrue({"rooms[1].id", "basis.departments[0].minutes"} <=
                        {item["path"] for item in response.output["issues"]})

    def test_station_set_follows_published_draft_and_access(self):
        response = invoke("audit_program", self.args, self.work)
        self.assertIsNone(response.error, response.output)
        self.data.update(response.publish)
        self.work.versions["draft"] = 5
        info = invoke("journey_stations", {"draft_version": 5}, self.work)
        self.assertEqual(info.output["stations"]["staff"], ["r"])
        trip = {"id": "j", "actor": "staff", "stops": ["l", "r"]}
        args = {"draft_version": 5, "journeys": [trip]}
        for stop in ("l", "unknown"):
            trip["stops"][0] = stop
            bad = invoke("publish_brief", args, self.work)
            self.assertFalse(bad.publish)
            self.assertEqual(bad.output["issues"][0]["path"], "journeys[0].stops[0]")
        trip.update(actor="patient", stops=["l", "r"])
        result = invoke("publish_brief", args, self.work)
        self.assertEqual(result.publish["brief"]["rooms"], self.args["rooms"])
        self.work.versions["draft"] += 1
        self.assertEqual(invoke("publish_brief", args, self.work).error, "stale_version")
        self.work.versions["project"] += 1
        self.assertFalse(invoke("journey_stations", {"draft_version": 6}, self.work).publish)
        self.assertEqual(invoke("journey_stations", {"draft_version": 6}, self.work).error,
                         "stale_version")
