import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.kernel.execution import run
from backend.kernel.model import ModelError
from backend.kernel.store import ProjectConflict, ProjectStore
from backend.kernel.tools import area_schedule


def decision(action, *targets):
    return {"action": action, "targets": list(targets), "plan_steps": ["检查成果"], "message": "核对"}


def draft(quote, source="brief"):
    return {"facts": [{"source": source, "quote": quote}], "proposals": ["保持入口附近可候诊"], "gaps": []}


class KernelTests(unittest.TestCase):
    rooms = [{"name": "诊室", "count": 3, "unit_m2": 12.5}]

    def execute(self, sequence, targets=None):
        replies = iter(sequence)
        return run(lambda *_: next(replies), goal="编制需求并核算面积", context={"rooms": self.rooms},
                   targets=targets, max_steps=len(sequence))

    def test_finish_requires_every_committed_artifact(self):
        state = self.execute([decision("area", "area", "plan"), decision("finish", "area", "plan"),
                              decision("finish", "area")])
        self.assertEqual(state["status"], "partial")
        self.assertEqual(state["artifacts"]["area"]["net_m2"], "37.5")
        self.assertIn("plan", state["history"][1]["error"])
        self.assertEqual(state["targets"], ["area", "plan"])
        self.assertIn("error", state["history"][2])

    def test_explicit_goal_cannot_be_replaced_by_model(self):
        state = self.execute([decision("area", "area")], targets=["plan"])
        self.assertEqual(state["status"], "blocked")
        self.assertFalse(state["artifacts"])

    def test_unregistered_action_has_no_side_effects(self):
        state = self.execute([decision("write_rhino", "plan"), decision("stop", "plan")])
        self.assertIn("未获授权", state["history"][0]["error"])
        self.assertEqual(state["status"], "blocked")
        self.assertFalse(state["artifacts"])

    def test_untraceable_fact_does_not_become_project_input(self):
        state = self.execute([decision("requirements", "requirements"),
                              draft("已经审查通过"),
                              decision("stop", "requirements")])
        self.assertIn("原文", state["history"][0]["error"])
        self.assertFalse(state["artifacts"])

    def test_invalid_room_cannot_commit_partial_area(self):
        for invalid in (False, -3, float("inf"), "12"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                area_schedule({"context": {"rooms": self.rooms + [{"name": "无效", "count": 1, "unit_m2": invalid}]}})

    def test_current_artifact_is_visible_but_model_cannot_mutate_state(self):
        observed = []

        def model(_, state):
            observed.append(list(state["artifacts"]))
            if len(observed) == 1:
                return decision("area", "area")
            state["artifacts"].clear()
            return decision("finish", "area")

        result = run(model, goal="核算", context={"rooms": self.rooms})
        self.assertEqual(observed, [[], ["area"]])
        self.assertEqual(result["status"], "completed")
        self.assertIn("area", result["artifacts"])

    def test_provider_failure_keeps_accepted_work(self):
        def model(_, state):
            if state["artifacts"]:
                raise ModelError("离线")
            return decision("area", "area", "requirements")

        result = run(model, goal="面积及草稿", context={"rooms": self.rooms})
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["message"], "离线")
        self.assertEqual(set(result["artifacts"]), {"area"})

    def test_resume_revises_project_and_keeps_historical_inputs(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "项目.sqlite3"
            responses = iter([decision("area", "area", "requirements"),
                              decision("requirements", "area", "requirements"), draft("入口朝南"),
                              decision("finish", "area", "requirements")])
            first = run(lambda *_: next(responses), goal="核算并拟需求", store=ProjectStore(path),
                        context={"brief": "入口朝南", "rooms": self.rooms})
            self.assertEqual(first["status"], "completed")
            self.assertEqual(first["artifact_versions"]["requirements"]["reads"], {"area": 1})

            observed = []
            responses = iter([decision("finish", "area", "requirements"),
                              decision("requirements", "area", "requirements"), draft("入口朝北"),
                              decision("finish", "area", "requirements")])

            def model(_, packet):
                observed.append(packet)
                return next(responses)

            resumed = run(model, store=ProjectStore(path), context={"brief": "入口朝北"})
            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(observed[0]["artifacts"].keys(), {"area"})
            self.assertIn("requirements", resumed["history"][len(first["history"])]["error"])
            self.assertEqual(observed[2]["context"]["brief"], "入口朝北")
            self.assertEqual(resumed["artifact_versions"]["area"]["version"], 1)
            self.assertEqual(resumed["artifact_versions"]["requirements"]["version"], 2)
            _, snapshot = ProjectStore(path).load()
            self.assertEqual(snapshot["context"]["brief"], ["", "入口朝南", "入口朝北"])
            self.assertEqual(snapshot["artifacts"]["requirements"][0]["value"]["facts"][0]["quote"], "入口朝南")

    def test_wait_and_resume_with_validated_required_input(self):
        with TemporaryDirectory() as folder:
            store = ProjectStore(Path(folder) / "clinic.sqlite3")
            question = decision("ask", "area") | {"reason": "missing_input", "field": "rooms"}
            result = run(lambda *_: question, goal="核算净面积", store=store)
            self.assertEqual(result["pending"]["field"], "rooms")
            same = run(lambda *_: self.fail("等待期间不应再次调用模型"), store=store)
            self.assertEqual(same["project_revision"], result["project_revision"])
            answers = iter([question, decision("area", "area"), decision("finish", "area")])
            result = run(lambda *_: next(answers), store=store, context={"rooms": self.rooms})
            self.assertIn("已有资料", result["history"][1]["error"])
            self.assertEqual(result["artifacts"]["area"]["net_m2"], "37.5")
            self.assertEqual(result["status"], "completed")

    def test_interrupted_invocation_restores_last_verified_receipt(self):
        with TemporaryDirectory() as folder:
            store = ProjectStore(Path(folder) / "clinic.sqlite3")

            def model(_, packet):
                if packet["artifacts"]:
                    raise KeyboardInterrupt()
                return decision("area", "area")

            with self.assertRaises(KeyboardInterrupt):
                run(model, goal="核算净面积", context={"rooms": self.rooms}, store=store)
            resumed = run(lambda *_: decision("finish", "area"), store=store)
            self.assertEqual([step["status"] for step in resumed["history"]], ["accepted", "completed"])
            self.assertEqual(resumed["artifact_versions"]["area"]["version"], 1)

    def test_project_rejects_a_stale_writer(self):
        with TemporaryDirectory() as folder:
            store = ProjectStore(Path(folder) / "clinic.sqlite3")
            version = store.save(0, {"version": "first"})
            store.save(version, {"version": "updated"})
            with self.assertRaises(ProjectConflict):
                store.save(version, {"version": "stale"})
            self.assertEqual(store.load(), (2, {"version": "updated"}))

    def test_later_commission_has_project_context_but_requires_its_own_draft(self):
        with TemporaryDirectory() as folder:
            store = ProjectStore(Path(folder) / "clinic.sqlite3")
            question = decision("ask", "requirements") | {"reason": "design_choice", "message": "入口放哪边？"}
            run(lambda *_: question, goal="拟社区门诊需求", store=store)
            replies = iter([decision("requirements", "requirements"), draft("采用北侧入口", "answer"),
                            decision("finish", "requirements")])
            first = run(lambda *_: next(replies), store=store, answer="采用北侧入口")
            self.assertEqual(first["status"], "completed")

            def inspect_then_try_finish(_, packet):
                self.assertEqual(packet["earlier_decisions"][0]["text"], "采用北侧入口")
                self.assertIn("requirements", packet["artifacts"])
                return decision("finish", "requirements")

            later = run(inspect_then_try_finish, goal="拟新的护理站需求", store=store, max_steps=1)
            self.assertEqual(later["status"], "blocked")
            self.assertEqual(later["delivered_targets"], [])
            self.assertIn("requirements", later["history"][0]["error"])
