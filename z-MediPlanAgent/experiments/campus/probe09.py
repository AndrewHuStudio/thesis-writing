"""Disposable, explicitly synthetic interface fixture. Never loaded by the real solver."""

from tools.layered_program import classify, programme, expand


def probe(label, b, prior):
    p = b["problem"]
    groups, staff, windows, duties = classify(b)
    patient = [u for u, keys in groups.items() if set(keys) - staff or set(keys) & windows]
    dual = [u for u in patient if any("waste" in duties[k] for k in groups[u])]
    main = [u for u in patient if u not in dual]
    # An offline test of the full graph, not passed to any agent or checkpoint.
    public = [
        dict(id="F", parent="main", name="样例前厅", shape="hall", services=main[:2]),
        dict(id="CP", parent="F", name="样例诊疗", shape="gallery", services=dual),
    ]
    if main[2:]:
        public.append(dict(id="R", parent="F", name="样例候诊", shape="gallery", services=main[2:]))
    back = [
        dict(id="SL", parent="F", gates=["staff", "logistics"], name="样例工作"),
        dict(id="DW", parent="CP", gates=["waste"], name="样例收运"),
    ]
    from layout_engine.site import approach_face

    if approach_face(p, "staff") != approach_face(p, "logistics"):
        back[0]["gates"] = ["staff"]
        back.append(dict(id="LX", parent="SL", gates=["logistics"], name="样例补给"))
    a = dict(
        concept=dict(public=public, back=back, near=[], waiting="distribute", outline="compact", pitch=8.4),
        review=[dict(id="P1", action="prefer", reason="离线测试")],
        typology_review={},
    )
    i = programme(a, b, prior)
    i["coordination"] = dict(
        imaging="paired",
        observe="观察",
        work="local",
        pharmacy="handover",
        entrance="face",
    )
    i["brief09"] = True
    d = expand(i, b)
    from layout_engine.brief_grid import prepare
    prepare(d)
    ctl = dict(seed=0, local=0.32, rounds=5, stretch=1, clearance=3.2, pitch=8.4, macro=4)
    ctl["global"] = 4
    from layout_engine.layer_search import reserve, local_options
    from time import perf_counter

    start = perf_counter()
    g, s, c = d["graph"], d["sizes"], d["concept"]
    import os
    from layout_engine.programme_area import allocate, policy

    if os.getenv("MEDIPLAN_ROOM_TARGETS") == "programme-area/1":
        p, s = allocate(p, g, s, c, policy(p))
    ctl.update(estimate_groups=True, brief09=True)
    q, units = reserve(p, g, s, c, ctl)
    search = {"coarse": q}
    if "state" in q:
        _, search["locals"] = local_options(g, s, units, q["state"], ctl)
    failed = [k for k, v in search.get("locals", {}).items() if "verified" not in v["status"]]
    row = dict(
        errors=failed if "state" in q else ["macro", q["status"]],
        seconds=perf_counter() - start,
        search=search,
    )
    s = row["search"]
    ready = bool(
        "state" in s["coarse"]
        and s.get("locals")
        and all("verified" in x["status"] for x in s["locals"].values())
    )
    return dict(
        fixture="offline only",
        request=a,
        ready=ready,
        errors=row["errors"],
        rooms=len(p["rooms"]),
        compiled=len(d["access"]),
        seconds=row["seconds"],
        search=s,
        control=ctl,
        teams=d["pods"],
        graph=g,
        preference=i["review"],
    )
