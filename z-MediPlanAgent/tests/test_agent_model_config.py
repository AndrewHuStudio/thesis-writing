"""Configuration and tool round-trip checks for the agent chat endpoint."""

import io
import os
import runpy
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from core.model import APIYI_BASE_URL, ApiyiModel, decode, encode
from mediplan import main


CUSTOM = {"AGENT_MODEL": "deepseek-v4.1-flash-1017/hs14", "BaseURL": "https://tokease.cn/v1",
          "API_KEY": "fixture-tokease-key"}
LEGACY = {"APIYI_API_KEY": "fixture-apiyi-key"}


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

    def test_missing_settings_and_unsupported_options_cannot_start(self):
        from contextlib import redirect_stderr

        with TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
                patch("core.model.build_opener") as opener, redirect_stderr(io.StringIO()) as errors:
            root = Path(folder)
            config = root / "empty.env"
            config.touch()
            cli = ["--env-file", str(config), "--db", str(root / "empty.sqlite3")]
            self.assertEqual(main([*cli, "start", "Check"]), 2)
            self.assertIn("local API key", errors.getvalue())
            for option in ("--offline", "--mock-agent", "--replay"):
                with self.assertRaises(SystemExit) as exc:
                    main([*cli, "start", "Check", option])
                self.assertEqual(exc.exception.code, 2)
            opener.assert_not_called()

    def test_studio_export_requires_configuration_before_opening_the_store(self):
        from core.workspace import ROOT

        with TemporaryDirectory() as folder, patch("core.workspace.prepare_workspace"), \
                patch("tools.application_configuration.apply_settings"), \
                patch("core.observability.settings", return_value={}) as settings, \
                patch("core.model.build_opener") as opener:
            studio = str(ROOT / "studio.py")
            with patch("core.store.Store") as store, self.assertRaisesRegex(ValueError, "local API key"):
                runpy.run_path(studio)
            store.assert_not_called()
            settings.return_value = CUSTOM | {"MEDIPLAN_STUDIO_DB": str(Path(folder) / "studio.sqlite3")}
            graph = runpy.run_path(studio)["graph"]
            self.assertIn("specialist_analyst", graph.nodes)
            self.assertIn("specialist_topology", graph.nodes)
            opener.assert_not_called()

    def test_cli_reads_custom_endpoint_and_fails_on_invalid_response(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True), \
                patch("core.model.build_opener") as opener, redirect_stdout(io.StringIO()) as output:
            env_file = Path(directory) / ".env"
            env_file.write_text("\n".join(f"{key}={value}" for key, value in (LEGACY | CUSTOM).items()),
                                encoding="utf-8")
            transport = opener.return_value.open
            transport.side_effect = ValueError("invalid response")
            result = main(["--env-file", str(env_file), "--db", str(Path(directory) / "test.sqlite3"),
                           "start", "Look up the area memo", "--task-type", "read_state",
                           "--task-scope", encode({"keys": ["area_memo"]})])
        self.assertEqual(result, 1)
        state = decode(output.getvalue())
        self.assertEqual((state["status"], state["stop_reason"]), ("failed", "model_error"))
        self.assertEqual(transport.call_count, 1)
        for request_call in transport.call_args_list:
            request = request_call.args[0]
            self.assertEqual(request.full_url, CUSTOM["BaseURL"] + "/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + CUSTOM["API_KEY"])
            body = decode(request.data)
            self.assertEqual(body["model"], CUSTOM["AGENT_MODEL"])
            self.assertEqual(body["thinking"], {"type": "disabled"})
            self.assertEqual(body["max_tokens"], 9000)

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
            transport.side_effect = ValueError("invalid response")
            self.assertEqual(main([*cli, "start", "Budget probe", "--task-type", "conversation",
                                   "--task-tokens", "24"]), 1)
            paused = decode(output.getvalue())
            self.assertEqual(paused["pause_detail"]["kind"], "insufficient_tokens")
            self.assertEqual(transport.call_count, 0)
            output.seek(0)
            output.truncate()
            self.assertEqual(main([*cli, "resume", paused["task_id"], "--extend-tokens", "1"]), 1)
            resumed = decode(output.getvalue())
            self.assertEqual(resumed["status"], "failed")
            self.assertEqual(resumed["task_id"], paused["task_id"])
            self.assertEqual(resumed["token_budget"]["limit"], 25)
            self.assertEqual(transport.call_count, 1)
