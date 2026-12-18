"""Real publication boundaries, with synthetic commissions and no provider calls."""

from functools import partial

import pytest
from jsonschema import Draft202012Validator

from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from experiments.layout12.live import commission
from tools.layout12.agents_runtime import bundle


def team(store, case):
    store.seed({"project": case})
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

    return runtime, issue


PROGRAM = {
    "departments": [{"group": "内科", "clinics": 6}, {"group": "眼科", "clinics": 5}],
    "lab": True,
    "imaging": False,
    "pharmacy": True,
    "seats_per_clinic": 1.5,
    "additional_entries": ["staff"],
}
A = {"form": "forum", "focus": "眼科", "near": [["内科", "眼科"]]}
B = {"form": "street", "focus": "内科", "near": []}


def test_open_request_protects_the_brief_and_rejects_nonexistent_departments(tmp_path):
    case = commission("pilot")
    assert not {"schedule", "departments"} & case.keys()
    runtime, issue = team(Store(tmp_path / "study.db"), case)
    with pytest.raises(ToolError):
        issue("develop_program", **dict(PROGRAM, lab=False))
    issued = issue("develop_program", **PROGRAM)
    data = issued["case"]
    assert data["departments"] == {"内科": 6, "眼科": 5}
    assert data["brief"]["clinics"] == 11 and not data["brief"]["detailed"]
    assert data["project"]["lobby_min"] > 0
    with pytest.raises(ToolError):
        issue("organize_care", intents=[A, dict(B, focus="肝病中心")])
    issue("organize_care", intents=[A, B])
    assert "develop_program" not in runtime.agents["lead"].tools
    assert "select_plan" not in runtime.agents["reviewer"].tools
    assert "assess_plan" not in runtime.agents["layout"].tools
    issue("develop_program", **PROGRAM)
    assert runtime.store.describe(["organization"])["organization"][2]


def test_actual_geometry_resubmission_invalidates_review(tmp_path):
    runtime, issue = team(Store(tmp_path / "study.db"), commission("pilot"))
    issue("develop_program", **PROGRAM)
    issue("organize_care", intents=[A, B])
    with pytest.raises(ToolError):
        issue("explore_building", choices=[1], seed=0)
    study = issue("explore_building", choices=[1, 2], seed=0)
    assert len(study["method"]["trials"]) == 2 and len(study["plans"]) >= 2
    issue("select_plan", candidate=1)
    with pytest.raises(ToolError):
        issue("assess_plan", verdict="revise", return_to="none", concerns=["请调整"])
    issue("assess_plan", verdict="revise", return_to="layout", concerns=["请比较员工穿候诊路径"])
    issue("select_plan", candidate=2)
    assert runtime.store.describe(["review"])["review"][2]
    report = issue("assess_plan", verdict="accept", return_to="none", concerns=[])
    assert report["metrics"]["rooms"] == 5 + 11 + 2 * 8 + 1 + 1  # shared, clinics, support, store, lab
    assert report["metrics"]["lobby_usable"] is True and report["metrics"]["staff_m"] > 0
    issue("organize_care", intents=[B, A])
    values = runtime.store.describe(["study", "selection", "review"])
    assert all(item[2] for item in values.values())
    with pytest.raises(ToolError, match="obsolete"):
        issue("select_plan", candidate=1)


def test_frozen_commission_retests_a_different_geometry_and_preserves_department_scope(tmp_path):
    runtime, issue = team(Store(tmp_path / "study.db"), commission("frozen"))
    departments = [*PROGRAM["departments"], {"group": "儿科", "clinics": 4}]
    with pytest.raises(ToolError, match="科室"):
        issue(
            "develop_program", **dict(PROGRAM, departments=[*departments, {"group": "机动科", "clinics": 1}])
        )
    issue("develop_program", **dict(PROGRAM, departments=departments))
    issue("organize_care", intents=[dict(A, form="gallery"), dict(B, form="cross")])
    study = issue("explore_building", choices=[1, 2], seed=0)
    tested = [row["candidate"] for row in study["comparison"] if row["staff_wait"]]
    assert tested and len(study["plans"]) >= 2
    first = tested[0]
    issue("select_plan", candidate=first)
    approval = {"verdict": "accept", "return_to": "none", "concerns": []}
    with pytest.raises(ToolError, match="retest_staff_wait"):
        issue("assess_plan", **approval)
    issue("assess_plan", verdict="revise", return_to="layout", concerns=["核查医护入口穿候诊"])
    issue("select_plan", candidate=first)
    with pytest.raises(ToolError, match="retest_staff_wait"):
        issue("assess_plan", **approval)
    other = next(
        i for i, p in enumerate(study["plans"], 1) if p["rooms"] != study["plans"][first - 1]["rooms"]
    )
    issue("select_plan", candidate=other)
    check = issue("assess_plan", **approval)
    assert check["verdict"] == "accept" and not check["issues"]
    assert check["sources"]["selection"] == 3 and runtime.store.read(["review"])["review"][0] == 2
