"""Same-version trial receipts. Each registered caller supplies its own solver."""

from layout_engine.site import approach_face
from .group_brief import ORG, BRIEF, STUDY, FLOOR, current, make


def run_study(a, read, detail, method):
    from layout_engine.validation import measure
    from layout_engine.study import summary
    from layout_engine.packing import Conflict
    from layout_engine.boundaries import enclosure
    from layout_engine.site import anchors

    org = current(read, ORG, a["organization_revision"])
    p = current(read, BRIEF)["problem"]
    sources = org["sources"] | {ORG: a["organization_revision"]}
    o = org["intent"]
    if method == "weave":
        from layout_engine.gardens import exposure
    trials = []
    for c in a["controls"]:
        row = dict(control=c, errors=[])
        trials.append(row)
        try:
            plan = detail(p, o, c)
            r = measure(p, o, plan)
            row["errors"] = r["errors"]
            if r["errors"]:
                continue
            diag = enclosure(plan)
            lengths = r.get("lengths")
            metrics = summary(r)
            row.update(
                plan=plan,
                metrics=metrics,
                report=dict(
                    footprint=r["footprint"],
                    lobby=r["clear"]["$hall"],
                    **(
                        {"transfer": r["transfer"]}
                        if lengths is None
                        else dict(
                            reachable=r["reachable"],
                            routes={
                                t["id"] + t["role"]: round(lengths[t["id"]], 1) for t in p["trips"]
                            },
                        )
                    ),
                    axis_holes=diag["axis_holes"],
                    recess_m2=diag["unassigned_m2"],
                    gates={
                        k: [plan["names"][e["space"]], e["space"] == e["target"]]
                        for k, e in plan["entries"].items()
                    },
                    from_edge={k: approach_face(p, k) for k in anchors(p)},
                ),
            )
            if method == "weave":
                row["report"].update(exposure(plan))
                if "relations" in r:
                    row["report"]["relations"] = r["relations"]
                if lengths:
                    row["report"]["mean"] = round(sum(lengths.values()) / len(lengths), 1)
                if "care" in o:
                    from .unit_study import diagnostics

                    row["report"].update(diagnostics(p, o, plan, r["clear"]))
        except Conflict as exc:
            row["errors"] = [str(exc)]
    revision, prior = read([STUDY])[STUDY]
    extra = {}
    if "care" in o:
        from .unit_study import archive

        extra = dict(history=archive(prior, revision, sources), organization_reason=org["decision"])
    if prior and prior["sources"] == sources:
        for row in prior["trials"]:
            if not row["errors"] and row not in trials:
                trials.append(row)
    report = [
        dict(candidate=i, control=t["control"], errors=t["errors"][:4], **t.get("report", {}))
        for i, t in enumerate(trials, 1)
    ]
    return make(
        sources,
        intent=o,
        decision=a["decision"],
        base=read([FLOOR])[FLOOR][0],
        edit=0,
        report=report,
        trials=trials,
        **extra,
    )
