"""Small, network-free checks independent of any archived project or clinic data."""
from copy import deepcopy

import pytest

from agents import program_revision as revision
from core.tools import ToolError
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT, BRIEF, FLOOR, PROGRAM


def fixture():
    project = {"commission09": {"beds": 300}}
    data = {
        PROJECT: (1, project),
        BRIEF: (1, {"sources": {PROJECT: 1}, "proposed": {"source": fingerprint(project)}}),
        FLOOR: (0, None),
    }
    intent = {"project_revision": 1, "brief_revision": 1, "reason": "复核"}
    return data, intent


@pytest.mark.parametrize("change", ["project", "source", "forged", "floor", "brief"])
def test_recheck_in_publication_transaction(change):
    data, intent = fixture()
    read = lambda keys: {key: data[key] for key in keys}
    revision.check_base(read, intent)
    if change == "project":
        data[PROJECT] = (2, data[PROJECT][1])
    elif change == "source":
        data[BRIEF][1]["sources"][PROJECT] = 2
    elif change == "forged":
        data[BRIEF][1]["proposed"]["source"] = "f" * 64
    elif change == "floor":
        data[FLOOR] = (1, {})
    else:
        data[BRIEF] = (2, data[BRIEF][1])
    with pytest.raises(ToolError) as err:
        revision.revised(lambda *_: pytest.fail("producer must not run"), intent, "child", {}, read)
    assert err.value.code == ("published" if change == "floor" else "stale_source")


def test_revision_completion_keeps_history_but_only_accepts_own_successor():
    _, intent = fixture()
    state = dict(
        agent="analyst", parent_task_id="lead", task_id="child", completion_type="requirements",
        completion_scope={"operation": "program"},
        handoff_context={"source_task_id": "lead", "resume_from": "old", "revise_brief": intent},
        evidence=[
            dict(task_id=t, tool=PROGRAM.name, artifact={"key": BRIEF, "revision": r})
            for t, r in [("old", 1), ("other", 2), ("child", 3), ("child", 2)]
        ],
    )
    saved = deepcopy(state)
    assert revision.for_completion(state)["evidence"] == [state["evidence"][-1]]
    assert state == saved
    assert revision.grant(state | {"delegation_read_only": True}) is None
    assert revision.grant(state | {"agent": "topology"}) is None
    assert revision.grant(state | {"parent_task_id": "another"}) is None
    assert revision.grant(state | {"handoff_context": {}}) is None


def test_ordinary_assignment_has_no_revision_rights():
    assert revision.assignment(None, {}, {"assignment": "修订任务书"}) == {}
    _, intent = fixture()
    previous = dict(agent="analyst", status="blocked", scope={"operation": "program"},
                    read_only=True, resume_from=None)
    state = dict(agent="lead", completion_type="ground_delivery", completion_scope={"operation": "design"},
                 continuations={"old": previous})
    args = dict(agent="analyst", resume_from="old", revise_brief=intent)
    with pytest.raises(ToolError) as err:
        revision.assignment(None, state, args)
    assert err.value.code == "invalid_revision"
