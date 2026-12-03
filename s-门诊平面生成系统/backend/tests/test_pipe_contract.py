"""Exercise the wire contract at the same JSON-lines boundary consumed by Rhino."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import UUID

from run import main


PROJECT = Path(__file__).resolve().parents[2]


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
                with patch("sys.stdin", StringIO(json.dumps(request_data(case["request"])))), redirect_stdout(output):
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

    def test_room_types_for_the_editor(self):
        from integrations.resources import read_vocabulary
        output = StringIO()
        with patch("sys.stdin", StringIO("{}")), redirect_stdout(output):
            self.assertEqual(main(["room_types", "--pipe"]), 0)
        expected = {key: value for key, value in read_vocabulary()["type_names"].items() if key != "corridor"}
        self.assertEqual(json.loads(output.getvalue()), {"kind": "result", "room_types": expected})
