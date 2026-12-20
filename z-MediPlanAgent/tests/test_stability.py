"""Use frozen project inputs and the real graph. Only the model decisions are scripted."""

import json
from uuid import uuid4
from zipfile import ZipFile

from langgraph.checkpoint.memory import InMemorySaver

from core.store import Store
from experiments.performance_run import INPUT
from mediplan import graph_config, mediplan
from test_ground_design import action, assign
from test_runtime import ScriptedModel, finish


def project(tmp_path, key):
    with ZipFile(INPUT) as z:
        design = json.loads(z.read(key + ".json"))
    db = Store(tmp_path / "isolated.sqlite3")
    db.seed({k: design[k] for k in ("project", "design_brief", "ground_organization", "floor_layout")})
    return db


def run(db, model, task_type="ground_delivery", **scope):
    graph = mediplan(model, db, checkpointer=InMemorySaver())
    return graph.invoke(dict(goal="核实并交付", task_type=task_type, task_scope=scope or
                             dict(operation="design", review=True)), graph_config(str(uuid4())))


def receipts(state):
    return [json.loads(m["content"]) for m in state["messages"] if m["role"] == "tool"]


def test_f_wrong_explore_rejected_before_specialist_or_writes(tmp_path):
    db = project(tmp_path, "F")
    wrong = dict(operation="explore", project_revision=1, brief_revision=1)
    model = ScriptedModel(assign("layout", wrong), finish("blocked"), finish("blocked"))
    state = run(db, model)
    first = receipts(state)[0]
    assert not first["ok"] and "compose" in first["error"]["message"]
    assert "organization_revision" in first["error"]["message"]
    assert not state["continuations"]
    assert db.read(["ground_study"])["ground_study"] == (0, None)


def replay(db, model, **saved):
    """Restore the Lead decision point, using the same record shape as pre-fix checkpoints."""
    graph = mediplan(model, db, checkpointer=InMemorySaver())
    config = graph_config(uuid4().hex)
    graph.invoke(dict(goal="恢复设计", task_type="ground_delivery", task_scope=dict(operation="design", review=True)),
                 config, interrupt_before=["choose"])
    graph.update_state(config, saved, as_node="intake")
    return graph.invoke(None, config)


def test_f_current_publication_does_not_mask_unresolved_layout(tmp_path):
    db = project(tmp_path, "F")
    with ZipFile(INPUT) as z:
        report = json.loads(z.read("F.json"))["review"]
    db.seed({"floor_review_report": report})
    binding = db.read(["floor_layout"])["floor_layout"][1]["delivery"]
    rev = binding["study_revision"]

    def row(role, tool, key=None, data=None, **args):
        ref = {"key": key, "revision": rev if key == "ground_study" else 1}
        return dict(agent=role, tool=tool, arguments=args, task_id=role, call_id=tool,
                    receipt=dict(ok=True, data=data or ref), **({"artifact": ref} if key else {}))

    items = [row("layout", "study_ground_floor", "ground_study"),
             row("layout", "inspect_ground_study", study_revision=rev,
                 data=dict(comparison=[dict(candidate=binding["candidate"])])),
             row("layout", "select_ground_floor", "floor_layout"),
             *(row(role, "measure_floor_layout", revision=1, data={"assessment_sha256": binding["assessment_sha256"]})
               for role in ("layout", "lead")),
             row("reviewer", "review_floor_layout", "floor_review_report")]
    child = dict(agent="layout", status="blocked", scope=dict(operation="explore", project_revision=1,
                 brief_revision=1), read_only=False, resume_from=None, notes={}, references=[], publications=items[0:3:2])
    state = replay(db, ScriptedModel(finish(), finish("blocked")), evidence=items, continuations={"layout": child})
    assert state["status"] == "blocked"
    assert "layout" in receipts(state)[0]["error"]["message"]


def test_joint_explore_retains_advisory_rights_only(tmp_path):
    from experiments.layout07_cases import commission
    case = commission()
    db = Store(tmp_path / "joint.sqlite3")
    db.seed({"project": case["project"], "design_brief": case["brief"]})
    scope = dict(project_revision=1, brief_revision=1)
    model = ScriptedModel(assign("layout", scope | {"operation": "explore"}),
                          action("explore_layout_options", **scope, expected_revision=0, decision="比较方案"),
                          finish(), finish())
    state = mediplan(
        model, db, checkpointer=InMemorySaver()).invoke(dict(goal="联合试排", task_type="conversation"),
                                                       graph_config(uuid4().hex))
    assert receipts(state)[0]["data"]["status"] == "completed"
    assert "study_ground_floor" not in model.requests[1][1]
    assert db.read(["layout_options"])["layout_options"][1]["comparison"]
    assert db.read(["floor_layout"])["floor_layout"] == (0, None)
