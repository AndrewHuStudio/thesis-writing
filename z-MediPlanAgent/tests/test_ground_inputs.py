"""Site assumptions, infeasible anchors and explicit project protection."""

from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from core.store import Store
from mediplan import graph_config
from experiments.archived_app import mediplan
from test_ground_design import action, assign, request
from test_runtime import ScriptedModel, finish


def test_offsite_anchor_is_rejected_before_generation(tmp_path):
    import pytest
    from core.tools import ToolError
    from tools.ground_program import PROGRAM

    project = request()
    project["layout_site"]["entrance_anchors"][0]["point"] = [74, 90]
    db = Store(tmp_path / "offsite.sqlite3")
    db.seed({"project": project})
    with pytest.raises(ToolError, match="south"):
        PROGRAM.run(dict(project_revision=1, expected_revision=0, decision="核实入口"), db.read)
    assert db.read(["design_brief"])["design_brief"][0] == 0


def test_natural_language_commission_keeps_provisional_site_separate_from_user_facts(tmp_path):
    from core.tools import ToolError
    import pytest

    db = Store(tmp_path / "concept.sqlite3")
    scope = dict(operation="program")
    site = dict(width_m=92, depth_m=73, setback_m=6, basis="用户许可在假设用地上概念试排", expected_revision=0)
    m = ScriptedModel(assign("analyst", scope), action("propose_concept_site", **site),
                      action("program_ground_floor", project_revision=1, expected_revision=0,
                             proposal={"departments": {"全科": 5}, "floors": 1},
                             decision="单层诊所，待核实实际场地"), finish(), finish())
    g = mediplan(m, db, checkpointer=InMemorySaver())
    state = g.invoke(dict(goal="假设场地试排", task_type="requirements", task_scope=scope), graph_config(str(uuid4())))
    assert state["status"] == "completed"
    brief = db.read(["design_brief"])["design_brief"][1]
    assert brief["site"]["site_m2"]["status"] == "assumption"
    assert brief["site"]["buildable_footprint_m2"]["value"] == 4880
    from tools.ground_program import PROPOSE_SITE
    with pytest.raises(ToolError, match="existing"):
        PROPOSE_SITE.run(site | {"expected_revision": 1}, db.read)


def test_undersized_concept_can_be_revised_without_touching_real_projects(tmp_path):
    import pytest
    from core.tools import ToolError
    from tools.ground_program import PROJECT_SITE, PROPOSE_SITE
    from test_layout_delivery import publish

    site = dict(width_m=30, depth_m=24, setback_m=3, basis="小型门诊初步假设", expected_revision=0)
    db = Store(tmp_path / "small.sqlite3")
    publish(db, PROPOSE_SITE, PROJECT_SITE, site)
    update = site | dict(width_m=85, depth_m=70, expected_revision=1, basis="完整功能清单超过原假设容量")
    publish(db, PROPOSE_SITE, PROJECT_SITE, update)
    assert db.read_revision("project", 1)[0]["concept_assumption"]["width_m"] == 30
    real = Store(tmp_path / "real.sqlite3")
    real.seed({"project": request()})
    with pytest.raises(ToolError):
        publish(real, PROPOSE_SITE, PROJECT_SITE, update)
    assert real.read(["project"])["project"] == (1, request())
