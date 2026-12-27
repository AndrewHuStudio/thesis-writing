"""Fresh interpreter tests ensure original and candidate assembly paths never share imports."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent


@pytest.mark.parametrize("arm", ["A","B","C","D"])
def test_small_registered_entry_and_gates(arm):
    env = dict(os.environ, PYTHONPATH=str(HERE.parents[1]), PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE/"trial.py"), arm, "16", "--test"],
                         cwd=HERE, env=env, capture_output=True, text=True, encoding="utf8", timeout=90)
    assert run.returncode == 0, run.stdout + run.stderr
    trial = json.loads(run.stdout.splitlines()[-1])
    assert trial["status"] == "blocked"
    assert trial["revisions"] == [1,1,1,0]
    assert trial["solver_calls"] == 0
    assert trial["external_calls"] == 0
    assert "role_id_geometry_compiler" in trial["blockers"]
    assert trial["compiled"]["room_nodes"] == 16 and trial["compiled"]["physical_entrances"] == 5
    assert trial["feedback_visible"] == (arm != "A")
    assert trial["calls"] == dict(topology=int(arm in "BD"),layout=int(arm in "BCD"))
    assert trial["publication_reviews"] == dict(topology=2*int(arm in "BD"),layout=2*int(arm in "BCD"))
    assert trial["prompt_seen"] == (arm != "A")
    assert trial["authorization_violations"] == []


def test_distinct_networks_and_real_rejection():
    run = subprocess.run([sys.executable, "-B", "-X", "utf8", "alternatives.py", "--test"],
                         cwd=HERE, capture_output=True, text=True, encoding="utf8", timeout=100)
    assert run.returncode == 0, run.stdout + run.stderr
    results = json.loads(run.stdout.splitlines()[-1])
    assert [r["links"] for r in results] == [1, 2, 3]
    assert [r["cycle_rank"] for r in results] == [0, 0, 1]
    assert len({r["graph"] for r in results}) == 3
    assert results[0]["limited"] == ["consultation"] and not results[0]["advisory"]["types"]
    assert [r["advisory"]["types"]["consultation"]["aspect"] for r in results[1:]] == [1.25489,1.467359]
    assert all(r["negative_test"] == "history_citation" for r in results)
    assert all(not r["floor"] and r["blockers"] == ["role_id_geometry_compiler"] for r in results)
