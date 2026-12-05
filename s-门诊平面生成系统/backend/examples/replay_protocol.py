"""Exercise the wire contract at the same JSON-lines boundary consumed by Rhino."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import UUID

PROJECT = Path(__file__).resolve().parents[2]
runtime = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else PROJECT / "backend"
sys.path.insert(0, str(runtime))
os.environ.setdefault("MEDIPLAN_RESOURCE_ROOT", str(PROJECT.parent))
from run import main


def request_data(value):
    if isinstance(value, dict) and "$file" in value:
        return json.loads((PROJECT / value["$file"]).read_text(encoding="utf-8-sig"))
    if isinstance(value, dict):
        return {key: request_data(item) for key, item in value.items()}
    if isinstance(value, str) and value.startswith("$example/"):
        return str(PROJECT / "backend/examples" / value.removeprefix("$example/"))
    return value


class PipeContractTests(unittest.TestCase):
    def check_fields(self, actual, expected):
        if isinstance(expected, dict):
            for key, value in expected.items():
                self.assertIn(key, actual)
                self.check_fields(actual[key], value)
        else:
            self.assertEqual(actual, expected)

    def test_shared_responses(self):
        cases = json.loads((PROJECT / "contracts/pipe-v1.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]):
                output = StringIO()
                arguments = [case["operation"], "--pipe"]
                scope = case.get("execution_scope")
                with patch.dict(os.environ, {"MEDIPLAN_EXECUTION": json.dumps(scope) if scope else ""}), \
                     patch("sys.stdin", StringIO(json.dumps(request_data(case["request"])))), redirect_stdout(output):
                    if script := case.get("scripted_model"):
                        decisions = iter(script["decisions"])
                        def respond(config, prompt, data, publish, *, reader):
                            action, message = next(decisions)
                            return reader(iter([action + "\n", message]), publish)

                        with patch("run.api_config", return_value=None), \
                             patch("orchestration.coordinator.stream_chat", side_effect=respond), \
                             patch("orchestration.human_decision.uuid4", return_value=UUID(int=1)), \
                             patch("agents.requirements.actions.draft_program", return_value=script.get("draft")), \
                             patch("agents.requirements.floor_composition.ask_json", return_value=script.get("floor_edits")):
                            code = main(arguments + ["--allow-api"])
                    else:
                        code = main(arguments)
                self.assertEqual(code, case["exit"])
                rows = [json.loads(line) for line in output.getvalue().splitlines()]
                self.assertEqual(len(rows), len(case["events"]))
                for actual, expected in zip(rows, case["events"], strict=True):
                    self.check_fields(actual, expected)
                for key in case.get("absent_from_result", []):
                    self.assertNotIn(key, rows[-1])
                if scope:
                    lifecycle = [r["crew_tools"][0] for r in rows if r["kind"] == "crew_tool"]
                    self.assertEqual([tool["state"] for tool in lifecycle], ["running", "done"])
                    self.assertTrue(lifecycle[0]["id"])
                    self.assertEqual(lifecycle[0]["id"], lifecycle[1]["id"])
                    self.assertEqual(rows[-1]["execution"]["output_version"], rows[-1]["topology"]["checksum"])

    def test_traced_generation_returns_each_node_update_for_its_received_input(self):
        cases = json.loads((PROJECT / "contracts/pipe-v1.json").read_text(encoding="utf-8"))
        source = next(case["request"] for case in cases if case["name"] == "reviewed_plan")
        scope = dict(session_id="s", turn_id="t", invocation_id="generation", parent_task_id="t")
        output = StringIO()
        with patch.dict(os.environ, {"MEDIPLAN_EXECUTION": json.dumps(scope)}), \
             patch("sys.stdin", StringIO(json.dumps(request_data(source)))), redirect_stdout(output):
            self.assertEqual(main(["run", "--pipe"]), 0)
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        for worker in ("gcn", "generation", "evaluation"):
            work = [event for event in rows if event.get("stage") == worker]
            self.assertEqual([row["status"] for row in work[:3]], ["dispatched", "received", "running"])
            self.assertEqual(work[-1]["status"], "completed")
            sent, back = work[0]["handoff"], work[-1]["handoff"]
            self.assertEqual((sent["from"], sent["to"]), (back["to"], back["from"]))
            self.assertEqual(sent["invocation_id"], back["invocation_id"])
            self.assertEqual(work[1]["task_ref"], sent["invocation_id"])
            self.assertEqual(sent["parent_task_id"], scope["invocation_id"])
            self.assertEqual(sent["input_version"], back["input_version"])
            self.assertEqual(len(back["output_version"]), 64)

    def test_room_types_for_the_editor(self):
        from integrations.resources import read_vocabulary
        output = StringIO()
        with patch("sys.stdin", StringIO("{}")), redirect_stdout(output):
            self.assertEqual(main(["room_types", "--pipe"]), 0)
        expected = {key: value for key, value in read_vocabulary()["type_names"].items() if key != "corridor"}
        self.assertEqual(json.loads(output.getvalue()), {"kind": "result", "room_types": expected})


if __name__ == "__main__":
    unittest.main()
