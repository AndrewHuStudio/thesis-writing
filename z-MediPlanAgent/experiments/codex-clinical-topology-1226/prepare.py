"""Regenerate the registered Topology decisions and compare mandatory openings."""
import json
import sys
from pathlib import Path

from cases import HERE, OUT, runtime, replay, choose, data, proposal
from core.store import Store
from jsonschema import validate
from routes import audit, Routes


def publish(n, frozen, arm):
    path = OUT / "organize" / arm / f"{n}.sqlite3"
    path.parent.mkdir(exist_ok=True, parents=True)
    store = Store(path)
    seed = {k:v for k, (_, v) in frozen.items() if k != "ground_organization"}
    if not store.read(["project"])["project"][0]:
        store.seed(seed)
    assert all(store.read([k])[k] == frozen[k] for k in seed)
    assert store.read(["ground_organization"])["ground_organization"][0] == 0
    rt = runtime(n, store)
    name = "organize_ground_floor"
    assert name in rt.agents["topology"].tools
    tool = rt.tools[name]
    args = proposal(n)
    if arm != "old":
        args["clinical_routes"] = choose(seed["design_brief"])
    validate(args, tool.parameters)
    org = tool.run(args, store.read)
    return org, args


def run(n, arm):
    f, a = replay.source(n)
    org, args = publish(n, f, arm)
    before = f["ground_organization"][1]["intent"]
    after = org["intent"]
    keys = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    print(n, "intent delta", sorted(keys), flush=True)
    old = HERE.parent / "codex-cleanup-1226"
    base = json.loads((replay.ACCEPTANCE/old.name/"routes.json").read_bytes())["cases"][str(n)]
    original = replay.digest([f,a])
    assert base["input_sha256"] == original
    # Prior receipt metadata may drift when replaying the original call against
    # today's access_basis. Keep old arm byte-for-byte frozen. Verify current
    # organizer control and treatment differ ONLY by the access choice + binding.
    rebuild = org
    if arm == "old":
        assert keys <= {"binding", "prior_receipt", "inference_provenance"}
        org = f["ground_organization"][1]
    else:
        control, _ = publish(n, f, "old")
        original_intent = control["intent"]
        assert {k for k in after.keys() | original_intent.keys()
                if after.get(k) != original_intent.get(k)} == {"clinical_routes", "binding"}
    record = {}
    for v in range(2 if n == 46 else 1):
        p0, d0 = data(n, v, f)
        edited = f | {"ground_organization": (1,org)}
        p, d = data(n, v, edited)
        assert p0 == p
        assert all(d0["sizes"][r] == d["sizes"][r] for r in p["rooms"])
        report = audit(p, d)
        counts = report["counts"]
        assert report["roles"] == base["roles"] and not report["patient_controlled_exposure"]
        assert counts["clinics"] == counts["patient_via_wait"] == counts["staff_via_office"]
        if arm == "old":
            assert counts == base["counts"]
            assert d == d0
            assert data(n, v, f | {"ground_organization": (1,rebuild)}) == (p0,d0)
        else:
            assert counts["staff_office_to_clinic_no_wait"] == counts["clinics"]
        routes = Routes(p,d,None)
        rooms = {k: dict(name=r["name"], service=r["service"], size=d["sizes"][k],
                         gate_paths={who:routes.gate_path(who,k) for who in ("patient","staff","logistics","waste")})
                 for k,r in p["rooms"].items()}
        label = f"{n}-{arm}" + (f"-v{v}" if v else "")
        replay.save(HERE/"routes"/(label+".json"), report | dict(rooms=rooms))
        replay.save(HERE/"inputs"/(label+"-compiled.json"), d)
        record[v] = dict(graph_id=report["graph_id"], counts=counts, roles=report["roles"],
                         exposure=report["patient_controlled_exposure"], rooms=len(p["rooms"]),
                         gross=p["gross"], nodes=len(d["graph"]["nodes"]),
                         site_hash=replay.digest(p["layout_site"]), room_hash=replay.digest(p["rooms"]))
        print(n, v, counts, flush=True)
    replay.save(HERE/"inputs"/f"{n}-{arm}.json", dict(organization=org, args=args, source_hash=original,
                rebuilt_delta={k:[before.get(k),after.get(k)] for k in sorted(keys)},
                input_sha256=replay.digest([edited,a]), variants=record))
    return record


if __name__ == "__main__":
    arm = sys.argv[1]
    records = {n:run(n,arm) for n in (46,80,193)}
    if arm == "new":
        replay.save(HERE/"checkpoints/02.json", dict(
            stage="Registered organize_ground_floor + variants / compile_floor, mandatory opening audit",
            rules="explicit same-service trial decisions, no historical boxes; see inputs/*-new.json",
            prior="01.json", cases=records, outstanding="No whole floor or column clearance certified.",
            functions=["tools.clinical_routes.bind_routes", "tools.clinical_routes.apply_routes",
                       "layout_engine.clinical_routes.clinical_witness", "traffic_review.review"],
            logs=["topology-red.log","clinical-red-valid.log","clinical-test.log","relations-red.log",
                  "relations-green.log","role-green.log","collision-red.log","regression-08.log"]))
