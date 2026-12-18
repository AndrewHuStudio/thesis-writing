"""After the blind run, evaluate a private vestibule without granting a patient shortcut."""

from experiments.layout07bf.run import commission


def test_crossings_removed_without_loss_of_clinical_catchments():
    from experiments.layout07bf.relay import study

    c = commission("T")
    p = c["project"]
    p["joint_program"]["mandatory_halls"] = list(p["joint_program"]["hall_minima"])
    choices = study(c, limit=2)
    assert choices["comparison"]
    for r in choices["alternatives"]:
        m = r["metrics"]
        assert m["through"] == m["clinics"] == m["fit"] == 24
        assert m["staff"]["via_wait"] == 0
        assert m["logistics"]["shared_patient_doors"] == 0
        assert m["extended"]["complete"] == 24
        grants = {z["id"]: set(z["transit_node_ids"]) for z in r["patch"]["entrance_assignments"]}
        assert len([k for k in grants["staff"] if k.startswith("work_")]) == 3
        assert not any(k.startswith("work_") for k in grants["patients"])
        assert not any(k.startswith("wait") for k in grants["staff"])
