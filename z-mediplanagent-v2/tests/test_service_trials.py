"""Verify the optional planning mandate without opening a job or consulting a provider."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from app.cli import ROOT
from app.launch import assemble, launch
from core.authority import design_review
from core.data import Denied, decode, fingerprint
from core.disclosure import policies
from core.handoff import delegation_goals
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages
from deployment import operator_host
from test_agents_commission import NativeTurns
from test_macos_operator import survey


class ServiceTrials(TestCase):
    def test_analyst_preview_uses_a_delegable_goal_and_actual_initial_tools(self):
        payload = survey()
        result = launch("check", payload, design=True)
        case = NativeTurns()
        self.addCleanup(case.doCleanups)
        project = payload["project"]
        case.start(project)
        _, catalog, _ = assemble()
        _, case.access = design_review(catalog, project_view=result["scope_preview"]["project_view"])
        case.parent = case.current(case.parent)
        case.wires = policies(case.roles, case.prompts, case.access, project, reads=case.session.reads)
        child = case.child("Analyst")
        context = decode(child.messages[1]["content"])
        goals = delegation_goals(case.roles["Lead"], case.access.tools, available={"project"})
        self.assertEqual(context["goal"], max(goals["Analyst"], key=lambda s: len(s.encode())))
        self.assertNotEqual(context["goal"], project["commission"])
        context["task"] = fingerprint(["Analyst", project])[:32]
        policy = policies(case.roles, case.prompts, case.access, project)["Analyst"]
        raw = body(MODEL, first_messages(case.prompts["Analyst"], context), child.definitions, policy=policy)
        self.assertEqual(result["outbound"]["Analyst"], {"bytes": len(raw), "sha256": sha256(raw).hexdigest()})

    def test_mandate_is_bound_to_review_and_visible_only_to_planners(self):
        payload = survey()
        original = deepcopy(payload)
        normal = launch("check", payload, design=True)
        review = launch("check", payload, design=True, service_trials=True)
        self.assertNotIn("service_trials", normal["scope_preview"])
        self.assertTrue(review["scope_preview"]["service_trials"])
        self.assertEqual(normal["project"], review["project"])
        self.assertEqual(normal["requirements"], review["requirements"])
        roles, catalog, prompts = assemble()
        for enabled in (False, True):
            _, grant = design_review(catalog, project_view=review["scope_preview"]["project_view"],
                                     service_trials=enabled)
            for name, policy in policies(roles, prompts, grant, payload["project"]).items():
                messages = first_messages(prompts[name], dict(task="a"*32, goal=payload["project"]["commission"],
                                          data=payload, versions={"project": 1}))
                raw = body(MODEL, messages, policy.tools, policy=policy)
                sent = decode(decode(raw)["messages"][1]["content"])
                if enabled and name in ("Lead", "Analyst"):
                    for term in ("开诊时长", "服务效率", "待核"):
                        self.assertIn(term, sent["service_trials"])
                else:
                    self.assertNotIn("service_trials", sent)
        checked = operator_host.verify(payload, service_trials=True)
        self.assertEqual(checked["outbound"], review["outbound"])
        self.assertEqual(checked["attempts"], 0)
        self.assertFalse(checked["admitted"])
        self.assertEqual(payload, original)

    def test_approval_must_match_the_review_and_requires_a_reviewed_design(self):
        payload = survey()
        with self.assertRaisesRegex(Denied, "invalid_action"):
            launch("check", payload, service_trials=True)
        _, catalog, _ = assemble()
        with self.assertRaisesRegex(Denied, "invalid_scope"):
            design_review(catalog, service_trials=True)
        with TemporaryDirectory(dir=ROOT / "tests") as folder:
            for enabled in (False, True):
                review = launch("check", payload, design=True, service_trials=enabled)
                with self.assertRaisesRegex(Denied, "review_changed"):
                    operator_host._approved(Path(folder) / "new", review, True, service_trials=not enabled)
