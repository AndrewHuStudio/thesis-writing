"""Real artifact and tool boundaries. These checks make no provider calls."""

from functools import partial

import pytest
from jsonschema import Draft202012Validator

from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from experiments.layout10.live import commission
from experiments.layout11.live import draw
from tools.layout10.agents import ARTIFACTS as BASELINE


@pytest.fixture
def team(tmp_path, request):
    from tools.layout11.agents_runtime import bundle

    store = Store(tmp_path / "roles.db")
    case = commission(draw("geometry", "notch", 1))
    store.seed({"project": case | {"requested_intents": getattr(request, "param", 1)}})
    runtime = bundle(None, store)

    def issue(name, **args):
        tool = runtime.tools[name]
        key = tool.publishes
        spec = runtime.artifacts[key]
        version = store.read([key])[key][0]
        params = dict(expected_revision=version, decision="检验", **args)
        Draft202012Validator(tool.parameters).validate(params)
        store.publish(
            f"{name}_{version}",
            key=key,
            expected_revision=version,
            request=[tool.name, params],
            produce=partial(tool.run, params),
            validate=partial(validate_value, key, spec),
            dependencies=spec.dependencies,
        )
        return store.read([key])[key][1]

    issue("develop_program", rows=[])
    return runtime, issue


A = {"method": "auto", "focus": "内科", "side": "north", "near": [["全科", "内科"]], "public": "entry"}
B = dict(A, method="slicing", side="west", public="distributed")


@pytest.mark.parametrize("team", [2], indirect=True)
def test_comparison_commission_requires_both_proposals_and_trials(team):
    _, issue = team
    with pytest.raises(ToolError, match="两个"):
        issue("organize_care", required=[], strategy="flow", intents=[A])
    issue("organize_care", required=[], strategy="flow", intents=[A, B])
    issue("explore_building", choices=[2], seed=11)
    with pytest.raises(ToolError, match="试算"):
        issue("select_plan", reference="I2-C1")


def test_intent_has_real_departments_and_preserves_the_brief(team):
    runtime, issue = team
    assert "intents" not in BASELINE["organization"].schema["properties"]
    assert "organize_care" not in runtime.agents["layout"].tools
    assert "select_plan" not in runtime.agents["topology"].tools
    assert "assess_plan" not in runtime.agents["layout"].tools
    for bad in (dict(A, focus="未知科室"), dict(A, near=[["全科", "儿科"]])):
        with pytest.raises(ToolError, match="未知|儿科"):
            issue("organize_care", required=[], strategy="flow", intents=[bad])
    with pytest.raises(ToolError, match="重复"):
        issue(
            "organize_care", required=[], strategy="flow", intents=[A, dict(A, near=[["内科", "全科"]])]
        )
    org = issue("organize_care", required=[], strategy="flow", intents=[A, B])
    assert org["required"] == [["药房", "取药区"]]
    assert org["intents"] == [A, B]
    issue("develop_program", rows=[])
    assert runtime.store.describe(["organization"])["organization"][2] is True


def test_layout_cannot_add_a_concept_or_substitute_a_department(team):
    runtime, issue = team
    issue("organize_care", required=[], strategy="compact", intents=[A])
    with pytest.raises(ToolError, match="已有构思"):
        issue("explore_building", choices=[2], seed=11)
    context = runtime.task_context({"agent": "layout"})
    assert context["organization"]["intents"] == [A]
    assert context["required"] == [["药房", "取药区"]]
    assert context["buildable"] and context["entrances"]["topology:lobby:1"][1] == 0
    assert "study" not in context


def test_measured_feedback_uses_actual_locations_and_door():
    from tools.layout11.agents_design import measured

    plan = {
        "rooms": [
            {"box": [0, 0, 2, 2], "kind": "consultation", "group": "内科", "net": 4},
            {"box": [2, 0, 8, 2], "kind": "treatment", "group": "内科", "net": 12},
            {"box": [8, 0, 10, 2], "kind": "consultation", "group": "全科", "net": 4},
            {"box": [0, 2, 10, 4], "kind": "hall", "group": "内科", "net": 20},
        ],
        "doors": [{"segment": [[4, 4], [6, 4]], "spaces": ["public", "topology:lobby:1"]}],
        "params": {"method": "growth"},
    }
    values = measured(plan, A)
    assert values["method"] == "growth"
    assert values["relative_xy"] == [0.4, 0.25]
    assert values["group_distances_m"] == [["全科", "内科", 5]]
    assert values["hall_from_door_m"] == 1


def test_intent_reaches_real_geometry_and_new_topology_invalidates_review(team):
    from experiments.layout10.audit_site import check

    runtime, issue = team
    issue("organize_care", required=[], strategy="balanced", intents=[A, B])
    study = issue("explore_building", choices=[1, 2], seed=11)
    assert [t["choice"] for t in study["method"]["trials"]] == [1, 2]
    assert study["plans"]
    for row, plan in zip(study["comparison"], study["plans"], strict=True):
        intent = [A, B][row["choice"] - 1]
        assert row["n_issues"] == 0
        assert plan["params"]["intent"] == intent
        assert row["measured"]["focus"] == intent["focus"]
        assert row["structure"] == plan["metrics"]["structure"][:12]
    visible = runtime.task_context({"agent": "layout"})["study"]
    assert set(visible) == {"I1", "I2"}
    references = {row["reference"] for group in visible.values() for row in group}
    assert len(references) == len(study["plans"])
    assert "I1-C1" in references
    with pytest.raises(ToolError, match="编号"):
        issue("select_plan", reference="I2-C1")
    selected = issue("select_plan", reference="I1-C1")
    assert selected["summary"] == study["comparison"][0]
    assert selected["summary"]["metrics"]["patient_m"] == study["plans"][0]["metrics"]["patient_m"]
    review = issue("assess_plan", verdict="accept", return_to="none")
    assert review["issues"] == []
    case = runtime.store.read(["project"])["project"][1]
    assert check(case, study["plans"][0])["ok"]
    issue("organize_care", required=[], strategy="flow", intents=[B])
    current = runtime.store.describe(["study", "selection", "review"])
    assert all(stale for _, _, stale in current.values())
