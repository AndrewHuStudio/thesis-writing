"""The role-specific index is evidence, never a new constraint or artifact."""
from copy import deepcopy
import json
import unittest

from graph.context import messages
from graph.state import initial, publish
from infrastructure.data import fingerprint


def room(key, name, department, access):
    return dict(id=key, name=name, department=department, access=access,
                function="走廊文字说明不算房间", min_area=6.2, max_area=9, min_side=2)


def project():
    state = initial("保留门诊到达与后台窗口", {"entrances": [
        dict(id="e", role="suggested"), dict(id="x", role="exit")]}, [], "design")
    brief = dict(rooms=[
        room("a", "候诊", "门诊", ["patient", "staff"]),
        room("b", "公共走道", "交通", ["patient", "staff"]),
        room("c", "检查", "诊疗", ["patient"]),
        room("d", "后台", "药事", ["staff"])],
        journeys=[dict(id="J", actor="patient", stops=["a", "c"],
                       windows=[dict(room="a", peer="d")])],
        site_items=[dict(id="outside", name="室外通道")],
        assumptions=["不可重发的原始长说明"])
    state.update(publish(state, "analyst", {"brief": brief}))
    return state


def view(state, role):
    return json.loads(messages(state | {"role": role})[1]["content"])


class HandoffFacts(unittest.TestCase):
    def test_published_schedule_gives_topology_station_pairs_not_required_doors(self):
        state = project()
        before = deepcopy(state)
        result = view(state, "topology")
        hints = result["协作提示"]
        self.assertIn("策划索引", hints)
        data = hints["策划索引"]
        self.assertEqual(data["房表版"], 1)
        self.assertEqual(data["站序来源"], "Analyst")
        self.assertEqual(data["跨部门站间段"]["示例"], [["J", "patient", "a", "c"]])
        self.assertIn("直通", data["跨部门站间段"]["核对"])
        self.assertEqual(data["按房名检索通道"]["示例"], ["b"])
        self.assertEqual(data["接驳待核"]["场地编号"], ["e", "x"])
        self.assertNotIn("患者入口绑定", data)
        self.assertNotIn("不可重发", str(data))
        self.assertNotIn("outside", str(data))
        self.assertEqual(result["brief"], state["brief"])
        self.assertEqual(state, before)

    def test_roles_receive_different_evidence_with_no_disclosure_of_unpublished_proposals(self):
        state = project()
        state["journeys"] = deepcopy(state["brief"]["journeys"])
        state["history"]["topology"] = [[dict(content="未发布草案原文")]]
        analyst = view(state, "analyst")["协作提示"]["策划索引"]
        self.assertEqual(analyst["站序来源"], "委托固定")
        self.assertEqual(analyst["分部门净面积"]["示例"][0], ["门诊", 1, 6.2, 9])
        self.assertNotIn("未发布草案原文", str(analyst))
        self.assertNotIn("跨部门站间段", analyst)
        lead = view(state, "lead")["协作提示"]["策划索引"]
        self.assertEqual(lead["窗口行程"]["示例"], ["J"])
        self.assertEqual(lead["跨部门站间段数"], {"patient": 1})
        self.assertNotIn("分部门净面积", lead)
        layout = view(state, "layout")["协作提示"]["策划索引"]
        self.assertEqual(layout["通道尺度"]["示例"], [["b", 2, 6.2, 9]])
        self.assertNotIn("窗口行程", layout)
        self.assertNotIn("策划索引", view(state | {"mode": "brief"}, "analyst")["协作提示"])

    def test_patient_entry_and_opening_pressure_are_bound_to_current_published_organization(self):
        state = project()

        def link(a, b, kind, *actors):
            return dict(a=a, b=b, kind=kind, actors=list(actors), reason="业务")

        org = dict(brief_digest=fingerprint(state["brief"]),
                   entrances=[dict(id="e", room="b", actors=["patient", "staff"]),
                              dict(id="x", room="c", actors=["patient"])],
                   waiting_services=[dict(room="a", serves=["b", "c"])],
                   links=[link("a", "b", "controlled_door", "patient", "staff"),
                          link("a", "b", "wall"), link("b", "c", "door", "patient"),
                          link("a", "c", "indirect", "patient"), link("a", "d", "window")])
        state.update(publish(state, "topology", {"topology": org}))
        data = view(state, "layout")["协作提示"]["策划索引"]
        self.assertEqual(data["患者入口绑定"]["示例"], [["e", "b"]])
        self.assertEqual(data["候诊服务"]["示例"], [["a", 2, 1]])
        self.assertEqual(dict(data["接面集中"]["房间及邻房数"]), dict(a=2, b=2, c=1, d=1))
        self.assertEqual(data["拓扑版"], 1)
        self.assertNotIn("患者入口绑定", view(state, "analyst")["协作提示"]["策划索引"])
        state.update(publish(state, "analyst", {"brief": state["brief"] | {"journeys": []}}))
        for current in (state, state | {"topology": org}):
            data = view(current, "layout")["协作提示"]["策划索引"]
            self.assertNotIn("拓扑版", data)
            self.assertNotIn("患者入口绑定", data)
            self.assertNotIn("候诊服务", data)
            self.assertEqual(data["房表版"], 2)

    def test_large_schedule_samples_all_flow_types_before_repeating_the_first(self):
        state = project()
        state["brief"]["journeys"] = [
            dict(id=str(i), actor="patient", stops=["a", "c"]) for i in range(12)]
        state["brief"]["journeys"].append(dict(id="S", actor="staff", stops=["b", "d"]))
        data = view(state, "topology")["协作提示"]["策划索引"]["跨部门站间段"]
        self.assertEqual(data["总数"], 13)
        self.assertLess(len(data["示例"]), 13)
        self.assertIn(["S", "staff", "b", "d"], data["示例"])
