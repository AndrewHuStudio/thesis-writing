"""Read back the registered observations, decisions and metric gaps. Never fits or solves."""
from collections import Counter
from itertools import product
import json

from candidate import HERE, verify
from history_service import Archive, GEOMETRY, ORGANIZATION
from tools.access_policy import digest
from layout_engine.validation import fingerprint
from trial import check, CONTROL, STEPS, task


def read(path):
    return json.loads(path.read_bytes())


def save(name, body):
    (HERE/name).write_text(json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False)+"\n",
                           encoding="utf8", newline="\n")


def audit_readback(raw, arm, archive, *, negative=0):
    returned = {}
    reads, dispositions = Counter(), Counter()
    errors = []
    for ev in raw["evidence"]:
        if not ev["receipt"]["ok"]:
            errors.append(ev["receipt"]["error"]["code"])
            continue
        if ev["tool"] != "consult_history":
            continue
        actor = ev["agent"]
        reads[actor] += 1
        result = ev["receipt"]["data"]
        check(actor == result["role"] and actor in ("topology", "layout"), "role drift")
        check(ev["arguments"]["queries"] == [v["query"] for v in result["records"]], "query mismatch")
        for evidence in result["records"]:
            check(archive.search(evidence["query"], arm=arm) == evidence, "receipt differs from source")
            check(evidence["query"]["topic"] in (GEOMETRY | ORGANIZATION), "unsupported condition")
            returned[(actor, result["binding"], evidence["evidence"])] = evidence
    check(errors == ["history_citation"] * negative, errors)
    reviews = raw.get("reviews") or dict(topology=raw["topical_decisions"], layout=raw["layout_review"])
    for actor, decisions in reviews.items():
        for row in decisions:
            fact = returned[actor,row["binding"],row["id"]]
            check(row["statistic"] == fact["metrics"][row["metric"]], "requoted metric changed")
            check(row["archive"] == archive.version and row["basis"] == fact["basis"]
                  and row["advisory_only"] and row["reason"].strip() and row["proposal"].strip(), row)
            dispositions[row["action"]] += 1
    return reads, dispositions


def matrix(archive):
    tasks = {}
    counts = Counter()
    cases = {r["rooms"]:r for r in read(HERE/"briefs_audit.json")["tasks"]}
    output = []
    for n in (16,46,80,193):
        p, c, topo = task(n)
        inputs = digest(p)
        if n in cases:
            check(inputs == cases[n]["project_sha256"], "legacy input changed")
        hashes = set()
        for arm in "ABCD":
            name = f"runs/{n}-{arm}.json"
            raw = read(HERE/name)
            s = raw["summary"]
            check((s["n"], s["arm"], s["input_sha256"], s["proposal_sha256"]) ==
                  (n, arm, inputs, digest(topo)), "input or arm mismatch")
            check(s["controls"] == CONTROL and s["steps"] <= CONTROL["max_steps"], s["controls"])
            check(s["status"] == "blocked" and s["revisions"] == [1,1,1,0] and not s["solver_calls"]
                  and raw["report"]["geometry"] is None and s["coordinates"] is None, "publication issue")
            check(s["llm_calls"] == s["cost_cny"] == s["external_calls"] == 0, "nonlocal")
            prior = read(HERE/"checkpoints/first-pass"/name)["summary"]
            for field in ("compiled","input_sha256","proposal_sha256","organization_sha256","revisions",
                          "publication_reviews","feedback_visible","blockers","calls","controls"):
                check(s[field] == prior[field], "repeat failed on "+field)
            reads, choices = audit_readback(raw, arm, archive)
            check(reads == Counter(s["calls"]) and sum(choices.values()) == sum(s["publication_reviews"].values()),
                  "receipt count mismatch")
            check(s["feedback_visible"] == (arm != "A") and s["handoff_visible"] == (arm in "BD"), "handoff")
            if arm != "A":
                feedback = raw["feedback"]
                check(feedback["organization_revision"] == feedback["study_revision"] == 1
                      and feedback["to"] == "topology" and feedback["blockers"] == s["blockers"], "feedback")
            check(raw["intent"]["binding"] == fingerprint({k:v for k,v in raw["intent"].items()
                                                           if k != "binding"}), "invalid organization")
            comp = s["compiled"]
            check(comp["room_nodes"] == n and comp["physical_entrances"] == len(c["entrances"]), "lost nodes")
            check(comp["required_clinical_contacts"] == c["required"], "lost contacts")
            check(set(c["entrances"]) == raw["intent"]["gates"].keys(), "lost gate")
            hashes.add((s["organization_sha256"], comp["graph_sha256"], s["prediction_input_sha256"]))
            counts.update(reads)
            counts.update(choices)
            counts.update(readbacks=int(s["feedback_visible"]), handoffs=int(s["handoff_visible"]))
            output.append(dict(task=n, arm=arm, receipt=name, calls=s["calls"], decisions=dict(choices),
                               intent_to_layout=s["handoff_visible"], feedback=s["feedback_visible"],
                               elapsed_s=s["graph_seconds"], steps=s["steps"], max_request_bytes=s["maximum_request_bytes"],
                               block=s["blockers"], published=False, physical=None, llm=None, actual_spend=0))
        check(len(hashes)==1, "changed intent under fixed decisions")
        tasks[n] = dict(input=inputs, contract=c["source_contract_sha256"], groups=len(c["groups"]),
                        gates=len(c["entrances"]), journeys=len(c["journeys"]), required_walls=len(c["required"]),
                        compiled_nodes=comp["all_nodes"], relations=comp["relations"],
                        compiled_graphs=len(hashes), graph=comp["graph_sha256"], intent=s["organization_sha256"])
    manual = read(HERE/"manual_scoped.json")
    for r in manual:
        audit_readback(r,"D",archive,negative=1)
        check(r["input"] == tasks[16]["input"] and not r["advice"]["applied"], "intervention mismatch")
        check(r["summary"]["floor"] == 0 and r["steps"] <= STEPS, "manual scope")
    check(len({r["summary"]["graph"] for r in manual}) == 3, "manual detection")
    return dict(tasks=tasks, conditions=CONTROL, readback=dict(counts), rows=output,
                counterfactual=[r["summary"] for r in manual],
                unmeasured=["generation_success", "coordinate_diversity", "physical_intent_realization",
                            "indoor_routes_by_role", "area_error", "openings", "columns", "actual_gate_positions",
                            "solver_seconds", "LLM_selection", "model_tokens", "inference_cost"])


def statistics(archive):
    tables = archive.tables
    plans = archive.cases
    queries = [dict(topic=k) for k in ("waiting","network","coverage","entrance","open_shape","courtyard")]
    queries.extend(dict(topic="space", label=k) for k in ("consultation","hall/wait","hall/arrival","corridor"))
    queries.extend(dict(topic="interface", label=k) for k in ("hall","staff_support","hospital_logistics",
                                                              "waste_handling","sterile_supply"))
    queries.extend(dict(topic=t,label=l,contains=["consultation"]) for t,l in
                   product(("unit","unit_shape"),("svg","primary")))
    queries.extend(dict(topic="access",label=k) for k in ("consultation|hall","consultation|corridor"))
    queries.extend(dict(topic="entrance",label=k) for k in ("main","staff","logistics"))
    queries.extend(dict(topic="network",sample_class=k) for k in "ABC")
    families = [archive.search(q) for q in queries]
    unit = Counter(r["basis"] for r in tables["unit"])
    network = [r["values"] for r in tables["network"]]
    public = Counter(has_cycle=sum(r["cycle_rank"]>0 for r in network),
                     has_branch=sum(r["branches"]>0 for r in network),
                     no_transit=sum(not r["transit_nodes"] for r in network),
                     named_street=sum(r["named_street_nodes"]>0 for r in network))
    return dict(version=archive.version, plans=len(plans), groups=len({p["source"] for p in plans.values()}),
                classes=dict(Counter(v["sample_class"] for v in plans.values())),
                eligible_controls=read(HERE/"sources.json")["audit"], unit=dict(unit),
                plans_with_svg=len({r["sid"] for r in tables["unit"] if r["basis"]=="svg"}),
                public=dict(public), results=families)


if __name__ == "__main__":
    verify()
    archive = Archive(HERE)
    summaries = matrix(archive)
    stats = statistics(archive)
    save("matrix.json",summaries)
    save("profiles.json",stats)
    print(summaries["readback"], stats["public"], stats["plans_with_svg"])
