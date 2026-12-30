"""The personal operator is outside the released application. No live key or HTTP."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.launch import assemble, version
from core.authority import wait_review
from core.data import Denied, fingerprint
from core.host import MODEL


class PersonalDeployment(unittest.TestCase):
    def setUp(self):
        self.config = f'BaseURL="https://tokease.cn/v1"\nAPI_KEY=fixture\nAGENT_MODEL={MODEL}\n'

    def test_only_approved_base_and_model_may_receive_the_key(self):
        from deployment.operator_host import connection
        self.assertEqual(connection(self.config + "LANGSMITH_TRACING=true\n", sending=True),
                         ("https://tokease.cn/v1/chat/completions", "fixture"))
        for text in (self.config.replace("tokease.cn", "tokease.cn.invalid"),
                     self.config.replace("https:", "http:"), self.config.replace("/v1", "/v1?q=x"),
                     self.config.replace(MODEL, "other"), self.config + "API_KEY=other\n",
                     self.config.replace("fixture", "two words")):
            with self.subTest(), self.assertRaises(Denied) as error:
                connection(text, sending=True)
            self.assertNotIn("fixture", str(error.exception))

    def test_preflight_does_not_need_the_provider_key(self):
        from deployment.operator_host import connection
        self.assertEqual(connection(self.config.replace("API_KEY=fixture", ""), sending=False),
                         ("https://tokease.cn/v1/chat/completions", None))

    def test_usage_reports_only_provider_token_counts_and_approved_tools(self):
        from core.store import Journal
        from core.provider import reserve_request
        from core.runtime import prepare_turn
        from core.disclosure import policies
        from core.authority import Permissions
        from core.provider import body
        from test_core_outbound import specimen
        roles, _, prompts = assemble()
        grant = Permissions({"Lead": ("read_commission",)}, False)
        project = specimen()
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            journal = Journal(Path(tmp) / "usage.sqlite")
            session = journal.begin("job", "decision", "run", 0, {"project": project}, 1)
            frame = prepare_turn(roles, prompts, session, grant, "Lead", project["commission"], "a"*32)
            policy = policies(roles, prompts, grant, project, reads=session.reads)["Lead"]
            seq = reserve_request(session, "Lead", "one", body(MODEL, frame.messages, frame.definitions, policy=policy))
            session.record(seq, usage={"total_tokens": 35, "debug": "private"}, names=["read_commission"])
            session.close()
            step, = journal.usage("job")["steps"]
            self.assertEqual(step["usage"], {"total_tokens": 35})
            self.assertEqual(step["tools"], ["read_commission"])
            self.assertNotIn("private", str(step))

    @unittest.skipUnless(os.name == "nt", "local operator uses Windows DPAPI")
    def test_isolated_install_is_pinned_and_never_overwrites_an_existing_install(self):
        from deployment.operator_host import add_project, install, invoke, open_install
        _, catalog, _ = assemble()
        fields, _ = wait_review(["a"*64], catalog)
        project = fingerprint({"project": {"commission": "工程委托"}})
        fields.update(project=project, build=version(), model=MODEL)
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "workspace") as tmp:
            target = Path(tmp) / "personal"
            review = dict(scope_preview=fields, build=version(), project=project)
            install(target, review)
            saved = (target / "release/core/host.json").read_bytes()
            self.assertIn(sha256(saved).hexdigest(), (target / "release/core/host.py").read_text("utf8"))
            self.assertNotIn(b"fixture", saved)
            self.assertFalse((target / "state").exists())
            record = open_install(target)
            local = invoke(target, "check", {"project": {"commission": "工程委托",
                                                       "source_sha256": sha256("工程委托".encode()).hexdigest()}})
            self.assertEqual(local["host"], "bound")
            self.assertEqual(local["build"], record["scope"]["build"])
            self.assertFalse(local["authorized"])
            self.assertEqual(local["attempts"], 0)
            self.assertFalse((target / "state").exists())
            with self.assertRaisesRegex(Denied, "already_installed"):
                install(target, review)
            with self.assertRaisesRegex(Denied, "project_already_started"):
                add_project(target, review)
            other = fingerprint({"project": {"commission": "独立委托"}})
            second = review | {"project": other, "scope_preview": fields | {"project": other}}
            add_project(target, second)
            self.assertEqual(saved, (target / other / "release/core/host.json").read_bytes())
            self.assertNotEqual(open_install(target / other)["job"], record["job"])
            self.assertEqual(open_install(target)["job"], record["job"])
            with self.assertRaisesRegex(Denied, "already_installed"):
                add_project(target, second)
            (target / "release/core/host.json").write_bytes(saved + b" ")
            with self.assertRaisesRegex(Denied, "release_changed"):
                open_install(target)
