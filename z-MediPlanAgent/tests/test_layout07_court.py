"""Clinical rows assigned to different branches must remain reachable through one declared hall."""

from experiments.layout07bf.run import commission


def test_default_engine_can_run_after_district_import():
    from tools.layout07.search import districts
    from tools.layout07 import explore
    from experiments.layout07_cases import commission as standard

    assert callable(districts)
    c = standard()
    snapshot = {"project": (1, c["project"]), "design_brief": (1, c["brief"])}
    result = explore(
        dict(project_revision=1, brief_revision=1, decision="回到原有单入口组织"),
        lambda keys: {k: snapshot[k] for k in keys},
    )
    assert result["comparison"]
    assert all(m["fit"] == m["clinics"] == 19 for m in result["comparison"])


def test_court_service_branches_preserve_all_instances_and_gate_rules():
    from experiments.layout07bf.court import study

    c = commission("T")
    c["project"]["joint_program"]["mandatory_halls"] = list(c["project"]["joint_program"]["hall_minima"])
    opts = study(c, limit=3)
    assert opts["comparison"]
    for r in opts["alternatives"]:
        m = r["metrics"]
        assert m["courts"] >= 1 and m["through"] == m["fit"] == 24
        assert m["staff"]["via_wait"] == m["logistics"]["shared_patient_doors"] == 0
        assert m["unusable_holes"] == 0
        edges = {frozenset((e["from_id"], e["to_id"])) for e in r["patch"]["relations"]}
        groups = {n["id"] for n in r["patch"]["nodes"] if n["semantics"]["type"] == "hall"}
        for key in groups:
            assert sum(key in e and any(z.startswith("pod") for z in e) for e in edges) == 2
