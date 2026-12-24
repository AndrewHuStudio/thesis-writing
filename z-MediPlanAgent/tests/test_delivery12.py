"""Negative publication probes. No floor is written by the test harness."""

from pathlib import Path
from core.store import Store, StaleState
from core.tools import ToolError
from tools.group_brief import BRIEF, ORG, FLOOR, PROJECT, STUDY, ALL, current, make
from agents.brief_design import choose
import pytest


def rejected(call, code):
    with pytest.raises(ToolError) as exc:
        call()
    assert exc.value.code == code
    return exc.value.code


def probes(path):
    store = Store(path)
    store.seed({PROJECT: dict(whole_design=True)})
    deps = lambda item: list(item["sources"].items())

    def write(key, n, value, token=None):
        return store.commit(
            token or key + str(n), key=key, expected_revision=n, value=value, dependencies=deps
        )

    # Synthetic *failed* candidate only. No plan, solver output, or completion receipt.
    write(BRIEF, 0, make({PROJECT: 1}))
    write(ORG, 0, make({PROJECT: 1, BRIEF: 1}, intent=dict(binding="test")))
    study = make(
        {BRIEF: 1, ORG: 1, PROJECT: 1},
        base=0,
        edit=0,
        intent=dict(binding="test"),
        trials=[dict(errors=["infeasible"])],
    )
    r = write(STUDY, 0, study)
    assert r == write(STUDY, 0, study)
    assert store.read([STUDY])[STUDY] == (1, study)
    assert store.read_revision(STUDY, 2) is None
    with pytest.raises(ValueError):
        write(STUDY, 0, study | dict(base=1))
    with pytest.raises(StaleState):
        write(STUDY, 0, study, "racing-write")
    a = dict(expected_revision=0, study_revision=1, candidate=1, decision="test")
    out = dict(replayed_revision=r["revision"])
    out["invalid"] = rejected(lambda: choose(a, store.read), "invalid_candidate")
    out["absent"] = rejected(lambda: choose(a | dict(candidate=2), store.read), "invalid_candidate")
    out["old_base"] = rejected(lambda: choose(a | dict(expected_revision=1), store.read), "floor_changed")
    out["revision"] = rejected(lambda: choose(a | dict(study_revision=2), store.read), "revision_mismatch")

    def swapped(keys):
        values = store.read(keys)
        if STUDY in keys:
            values[STUDY] = (1, study | dict(intent=dict(binding="alien")))
        return values

    out["alien"] = rejected(lambda: choose(a, swapped), "binding")
    write(ORG, 1, make({PROJECT: 1, BRIEF: 1}, intent=dict(binding="revision2")))
    out["obsolete"] = rejected(lambda: choose(a, store.read), "stale_source")
    assert store.read_revision(STUDY, 1)[0] == study
    assert store.describe(ALL)[STUDY][2] and store.read([FLOOR])[FLOOR][0] == 0
    return out


def test_selection_and_replay(tmp_path):
    assert probes(tmp_path / "store.sqlite3")["replayed_revision"] == 1


def test_cli_handoff_switch_is_narrow(tmp_path, monkeypatch):
    import mediplan
    import agents.brief_design as brief
    from unittest.mock import patch

    store = Store(tmp_path / "standalone.sqlite3")
    store.seed(
        {
            PROJECT: dict(
                layout_site={},
                campus=True,
                whole_design=True,
                commission09=dict(beds=300, specialties=[], functions="模拟委托"),
            )
        }
    )
    monkeypatch.setenv("MEDIPLAN_BUILDING_EXPERIMENT", "brief09")
    monkeypatch.delenv("MEDIPLAN_HANDOFF_EXPERIMENT", raising=False)
    monkeypatch.setenv("MEDIPLAN_ROOM_TARGETS", "programme-area/1")
    with patch.object(brief, "runtime", wraps=brief.runtime) as build:
        mediplan.mediplan(None, store)
        assert "structure11" not in build.call_args.kwargs and "contacts11b" not in build.call_args.kwargs
        monkeypatch.setenv("MEDIPLAN_HANDOFF_EXPERIMENT", "contacts11b")
        mediplan.mediplan(None, store)
        assert build.call_args.kwargs["structure11"] and build.call_args.kwargs["contacts11b"] == "rank"
        monkeypatch.delenv("MEDIPLAN_ROOM_TARGETS")
        with pytest.raises(ValueError, match="programme-area"):
            mediplan.mediplan(None, store)
    assert store.read([FLOOR])[FLOOR][0] == 0
