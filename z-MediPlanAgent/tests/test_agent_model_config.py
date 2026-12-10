"""Configuration and tool round-trip checks for the agent chat endpoint."""

import io
import os
from contextlib import redirect_stdout
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from core.model import APIYI_BASE_URL, ApiyiModel, decode, encode
from mediplan import main
from test_runtime import call, finish


CUSTOM = {"AGENT_MODEL": "deepseek-v4.1-flash-1017/hs14", "BaseURL": "https://tokease.cn/v1",
          "API_KEY": "fixture-tokease-key"}
LEGACY = {"APIYI_API_KEY": "fixture-apiyi-key"}


def tool_response(tool_call):
    response = io.BytesIO(("data: " + encode({"choices": [{
        "delta": {"tool_calls": [{"index": 0, **tool_call}]}, "finish_reason": "tool_calls",
    }]}) + "\n\ndata: [DONE]\n\n").encode())
    response.headers = Message()
    response.headers["Content-Type"] = "text/event-stream"
    return response


class AgentModelConfigTests(TestCase):
    def test_legacy_and_custom_credentials_are_selected_independently(self):
        legacy = ApiyiModel.from_agent_config(LEGACY)
        self.assertEqual((legacy.base_url, legacy.key, legacy.provider),
                         (APIYI_BASE_URL, LEGACY["APIYI_API_KEY"], "apiyi"))
        both = LEGACY | CUSTOM | {"BaseURL": CUSTOM["BaseURL"] + "/chat/completions/"}
        custom = ApiyiModel.from_agent_config(both)
        self.assertEqual((custom.base_url, custom.key, custom.provider),
                         (CUSTOM["BaseURL"], CUSTOM["API_KEY"], "tokease"))
        self.assertEqual(ApiyiModel.from_env(both), legacy)

    def test_rejects_incomplete_configuration_and_invalid_urls(self):
        with self.assertRaisesRegex(ValueError, "Set AGENT_MODEL, BaseURL and API_KEY together"):
            ApiyiModel.from_agent_config(LEGACY | {"BaseURL": CUSTOM["BaseURL"]})
        for invalid in ("http://tokease.cn/v1", "https://user@tokease.cn/v1", "https://tokease.cn/v1#"):
            with self.subTest(url=invalid), self.assertRaisesRegex(ValueError, "BaseURL must be an HTTPS URL"):
                ApiyiModel.from_agent_config(CUSTOM | {"BaseURL": invalid})

    def test_cli_reads_dotenv_and_returns_a_tool_result_to_the_new_endpoint(self):
        responses = [tool_response(call("read_state", {"keys": ["area_memo"]}, "read-1")),
                     tool_response(finish(text="词易配置测试完成")["tool_calls"][0])]
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True), \
                patch("core.model.build_opener") as opener, redirect_stdout(io.StringIO()) as output:
            env_file = Path(directory) / ".env"
            env_file.write_text("\n".join(f"{key}={value}" for key, value in (LEGACY | CUSTOM).items()),
                                encoding="utf-8")
            transport = opener.return_value.open
            transport.side_effect = responses
            result = main(["--env-file", str(env_file), "--db", str(Path(directory) / "test.sqlite3"),
                           "start", "Look up the area memo", "--task-type", "read_state",
                           "--task-scope", encode({"keys": ["area_memo"]})])

        self.assertEqual(result, 0)
        self.assertEqual(decode(output.getvalue())["status"], "completed")
        self.assertEqual(transport.call_count, 2)
        for request_call in transport.call_args_list:
            request = request_call.args[0]
            self.assertEqual(request.full_url, CUSTOM["BaseURL"] + "/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + CUSTOM["API_KEY"])
            body = decode(request.data)
            self.assertEqual(body["model"], CUSTOM["AGENT_MODEL"])
            self.assertEqual(body["thinking"], {"type": "disabled"})
            self.assertEqual(body["max_tokens"], 9000)
        tool_result, = [message for message in body["messages"] if message["role"] == "tool"]
        self.assertEqual(tool_result["tool_call_id"], "read-1")
        receipt = decode(tool_result["content"])
        self.assertEqual(receipt["tool"], "read_state")
        self.assertTrue(receipt["ok"])

    def test_cli_grants_tokens_to_the_original_paused_work(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True), \
                patch("core.model.build_opener") as opener, redirect_stdout(io.StringIO()) as output:
            root = Path(directory)
            env_file = root / ".env"
            settings = CUSTOM | {"AGENT_MAX_INPUT_TOKENS": "20", "AGENT_MAX_OUTPUT_TOKENS": "5"}
            env_file.write_text("\n".join(f"{key}={value}" for key, value in settings.items()), encoding="utf-8")
            db = root / "test.sqlite3"
            cli = ["--env-file", str(env_file), "--db", str(db)]
            transport = opener.return_value.open
            transport.return_value = tool_response(finish()["tool_calls"][0])
            self.assertEqual(main([*cli, "start", "Budget probe", "--task-type", "conversation",
                                   "--task-tokens", "24"]), 1)
            paused = decode(output.getvalue())
            self.assertEqual(paused["pause_detail"]["kind"], "insufficient_tokens")
            self.assertEqual(transport.call_count, 0)
            output.seek(0)
            output.truncate()
            self.assertEqual(main([*cli, "resume", paused["task_id"], "--extend-tokens", "1"]), 0)
            completed = decode(output.getvalue())
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(completed["task_id"], paused["task_id"])
            self.assertEqual(completed["token_budget"]["limit"], 25)
            self.assertEqual(transport.call_count, 1)
