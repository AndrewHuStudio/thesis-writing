"""06. Publish hierarchy first, resolve only the access authorised by the active programme."""

from dataclasses import replace
from functools import partial
from time import perf_counter
from core.model import ApiyiModel
from core.tools import object_schema, ToolError, SHORT_TEXT, REVISION
from layout_engine.layer_search import solve
from layout_engine.study import summary
from layout_engine.validation import fingerprint
from tools.group_brief import ALL, PROJECT, BRIEF, ORG, STUDY, FLOOR, BASE, POS, NAME, seq, make, current
from tools.group_design import ARTIFACTS, number
from tools.traffic_claims import commitments
from tools.layered_program import classify, programme, expand
from .group_design import GroundRuntime, progress, roles, STANDARDS
from .scale_design import (
    RestrictedTransport,
    consulted,
    instruments,
    access_basis,
    typology,
    usage,
    status as base_status,
)

MODE = "layers06"
PUBLIC = object_schema(
    id=NAME, parent=NAME, name=SHORT_TEXT, services=seq(NAME, 0, 30), shape={"enum": ["hall", "gallery"]}
)
BACK = object_schema(
    id=NAME, parent=NAME, name=SHORT_TEXT, gates=seq({"enum": ["staff", "logistics", "waste"]}, 1, 3)
)
CONCEPT = object_schema(
    public=seq(PUBLIC, 1, 14),
    back=seq(BACK, 1, 3),
    pitch=number(6, 9),
    waiting={"enum": ["distribute", "quiet"]},
    outline={"enum": ["compact", "axial", "perimeter"]},
    near=seq(seq(NAME, 2, 2), 0, 8),
)
REVIEW = object_schema(id=NAME, action={"enum": ["prefer", "reject"]}, reason=SHORT_TEXT)


def organize(a, read, patterns):
    b = current(read, BRIEF, a["brief_revision"])
    prior = access_basis(a, read, patterns)
    from tools.clinical_routes import bind_routes

    i = programme(a, b, prior)
    bind_routes(i, a, b)
    from os import getenv

    if getenv("MEDIPLAN_ROOM_TARGETS") == "programme-area/1":
        from layout_engine.programme_area import policy

        i["area_policy"] = policy(b["problem"])
    i["binding"] = fingerprint(i)
    return make(b["sources"] | {BRIEF: a["brief_revision"]}, intent=i, decision=a["decision"])


def variants(i, b):
    """Keep optional contacts separate from approved requirements, also when the score is high."""
    config = i["building"].get("structure")
    for v in ([3 - config["batch"]] if config else range(2)):
        try:
            d = expand(i, b, v)
            if "area_policy" in i:
                from layout_engine.programme_area import allocate

                d["effective"], d["sizes"] = allocate(
                    b["problem"], d["graph"], d["sizes"], d["concept"], i["area_policy"]
                )
                d["area_policy"] = i["area_policy"]
                d["preference"] = i.get("ranked", i["review"])
                if "coordination" in i:
                    from tools.coordinated_units import service_conflicts

                    conflicts = list(service_conflicts(d["graph"]))
                    if conflicts:
                        raise ToolError(
                            "service",
                            "候诊服务未成立。核对 distribute、柜台或请 Analyst 确认依据，不能用普通可达代替。"
                            + str(conflicts[:3]),
                        )
                    d["gates"] = i["gates"]
                d["main"] = i["gates"]["main"]
            if config:
                from tools.organization11 import compile_structure

                d = compile_structure(d, i)
        except (ValueError, ToolError) as exc:
            yield None, dict(variant=v, errors=[str(exc)])
            continue
        yield d, dict(variant=v, units=len(d["pods"]), soft=len(d["soft"]))


def study(a, read, *, solver=None):
    """A local replay may inject a solver. Model arguments and runtime defaults stay unchanged."""
    start = perf_counter()
    n, old = read([STUDY])[STUDY]
    o = current(read, ORG, a["organization_revision"])
    b = current(read, BRIEF)
    i = o["intent"]
    if i["binding"] != fingerprint({k: v for k, v in i.items() if k != "binding"}):
        raise ToolError("binding", "整楼构思与交接版本不符")
    if n and (
        n >= 2
        or old["sources"][ORG] == a["organization_revision"]
        or old["intent"]["binding"] == i["binding"]
        or (not old["trials"][0]["errors"] and not (i.get("brief09") and old.get("clinical_review")))
    ):
        raise ToolError("budget", "同一组织只试一次，仅首次失败可交回一份新组织")
    p = b["problem"]
    ctl = dict(
        seed=a["seed"], local=0.32, rounds=5, stretch=1, clearance=3.2, pitch=i["building"]["pitch"], macro=4
    )
    ctl["global"] = 4
    from os import getenv
    solver_mode = getenv("MEDIPLAN_LAYOUT_SOLVER", "envelope/1")
    if solver_mode not in ("envelope/1", "occupied-cells/1", "partitioned-cells/1", "site-capacity/1"):
        raise ToolError("layout_solver", f"Unsupported layout solver {solver_mode}")
    ctl["solver_mode"] = solver_mode
    if solver_mode in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1"):
        ctl.update(diagnose_contacts=True,conflict_neighborhood=True,core_minimize_budget=.4)
    if "area_policy" in i:
        # Never take another turn on a failed design. A newly published organization
        # may start with the coarser group guide if every previous macro solve timed out.
        last = old["report"][0]["attempts"] if n else []
        ctl.update(
            wall_repair=True, estimate_groups=bool(last) and all(rec.get("coarse") == "UNKNOWN" for rec in last)
        )
    attempts = []
    logs = []
    intent = i
    trial = dict(errors=["no verified layout"], control=ctl)
    for data, rec in variants(i, b):
        attempts.append(rec)
        if not data:
            continue
        try:
            row = (solve if solver is None else solver)(p, data, ctl)
        except (ValueError, ToolError) as exc:
            rec.update(errors=[str(exc)])
            continue
        search = row["search"]
        logs.append(dict(solver=search, pods=data["pods"], access=data["access"], variant=data["variant"]))
        rec.update(
            errors=row["errors"],
            seconds=row["seconds"],
            coarse=search["coarse"]["status"],
            steps=[
                dict(
                    turn=e["turn"],
                    status=e["position"]["status"],
                    errors=e["errors"][:3],
                    conflict=[v["spaces"] for v in e["gaps"][:3]] if e.get("gaps") else [],
                )
                for e in search["events"]
            ],
        )
        if row["errors"]:
            continue
        check = row["check"]
        if check["errors"]:
            raise ToolError("invalid", str(check["errors"][:4]))
        scope = usage(check, p, b)
        intent = i | row["intent"] | dict(claims=[], resolved=data["access"])
        chosen = commitments(intent, check)
        trial.update(
            errors=[], plan=row["plan"], metrics=summary(check), check=check, usage_scope=scope, claims=chosen
        )
        rec.update(
            usage=scope,
            footprint=check["footprint"],
            net=check["net"],
            actual_public=check["public"],
            relaxed=check["relaxed"][:6],
            rooms=len(p["rooms"]),
            doors=len(row["plan"]["doors"]),
        )
        break
    trial["seconds"] = round(perf_counter() - start, 4)
    return make(
        o["sources"] | {ORG: a["organization_revision"]},
        intent=intent,
        decision=a["decision"],
        trials=[trial],
        report=[dict(errors=trial["errors"], seconds=trial["seconds"], attempts=attempts)],
        base=read([FLOOR])[FLOOR][0],
        edit=0,
        search=logs,
    )


def status(store, state):
    role = state["agent"]
    data = store.describe(ALL)
    n, b, expired = data[BRIEF]
    if not b or expired:
        first = base_status(store, state)
        from os import getenv

        if getenv("MEDIPLAN_ROOM_TARGETS") == "programme-area/1":
            first["programme_target"] = first.pop("area_min")
            first["area_note"] = (
                "房间面积和门厅面积为策划目标，先组织流线。数量、站点、设备净空、功能与安全不得降级。"
            )
            if role == "analyst":
                first["room_fields"] = "名称、服务组、策划面积、座席/床位/工位或单元、现有分类"
        return first
    p = b["problem"]
    obs = dict(
        commission=p["commission"],
        demand=p["demand"],
        count=len(p["rooms"]),
        gross=p["gross"],
        revisions={k: r[0] for k, r in data.items()},
        stale=[k for k, r in data.items() if r[2]],
        criteria=b["criteria"],
        completion_check=progress(store, state),
        delegation_scope="analyst {operation:program} / topology {operation:organize,brief_revision:n} / layout {operation:compose,organization_revision:n}",
    )
    if role == "analyst":
        from tools.clinical import classify as clinical_type

        obs["room_types"] = {
            k: [r["name"], r["service"], r["area"], r["places"], clinical_type(r)[0]]
            for k, r in p["rooms"].items()
        }
        obs["conditions"] = b["clinical"]["requirements"]
    if role == "topology":
        from layout_engine.site import anchors, approach_face

        groups, internal, windows, duties = classify(b)
        obs["planning_note"] = (
            "厅与房间策划面积按组团与柱网协调，不自行给定硬门。仅借鉴候选，不外推整楼形状。"
            if __import__("os").getenv("MEDIPLAN_ROOM_TARGETS") == "programme-area/1"
            else "遵循冻结版本"
        )
        obs.update(
            groups={u: " ".join(k + p["rooms"][k]["name"] for k in keys) for u, keys in groups.items()},
            patient_services=sorted(
                u for u, keys in groups.items() if set(keys) - internal or set(keys) & windows
            ),
            approaches={k: "WSEN"[approach_face(p, k)] for k in anchors(p)},
            site=p["layout_site"]["buildable_areas"][0]["polygon"]["exterior"],
            duties={k: sorted(names) for k, names in duties.items()},
            windows=sorted(windows),
            lobby=p["brief"]["lobby"],
            requirements=b["clinical"]["requirements"],
            trips=[t["stops"] for t in p["trips"]],
            consulted=consulted(state, n),
        )
        if consulted(state, n):
            from tools.traffic_design import candidates

            obs["review_ids_only"] = candidates(b)
            obs["rule"] = "review.id 只能逐字使用本表 P 编号。唯一主厅 parent 为 main，其他段填实际父节点 ID。"
    _, o, expired = data[ORG]
    if o and not expired:
        obs.update(organization=o["intent"]["building"], basis=o["intent"]["typology_review"])
        if "clinical_routes" in o["intent"]:
            obs["clinical_routes"] = o["intent"]["clinical_routes"]
    m, s, expired = data[STUDY]
    if s:
        obs["feedback"] = dict(
            revision=m,
            obsolete=expired,
            report=s["report"][0],
            candidate=None if expired or s["trials"][0]["errors"] else 1,
        )
    return obs


class Runtime(GroundRuntime):
    def scoped_tools(self, state, available):
        tools = super().scoped_tools(state, available)
        scope = {k: t for k, t in tools.items() if k not in {"read_state", "read_artifact", "record_context"}}
        if state["agent"] == "topology":
            if not consulted(state, self.store.read([BRIEF])[BRIEF][0]):
                return {k: t for k, t in scope.items() if k in {"consult_access", "finish"}}
            brief=self.store.read([BRIEF])[BRIEF][1]
            if brief.get("prediction",{}).get("feature_protocol")!="query-path-153-47-12/1":
                scope.pop("consult_access", None)
        if state["agent"] == "layout" and any(
            e["tool"] == "study_ground_floor" and e["receipt"]["ok"] for e in state.get("evidence", ())
        ):
            return {"finish": scope["finish"]}
        return scope


def runtime(model, store, load_prompt, **limits):
    p = store.read([PROJECT])[PROJECT][1]
    if not all(p.get(k) for k in ("campus", "whole_design", "brief", "spatial")):
        raise ToolError("input", "仅受理门诊任务")
    if isinstance(model, ApiyiModel):
        model = RestrictedTransport(model)
    analyst, consult, _, publish, layout, select = instruments(p, store)
    fields = object_schema(
        **BASE,
        brief_revision=POS,
        concept=CONCEPT,
        review=seq(REVIEW, 0, 10),
        typology_review=publish.parameters["properties"]["typology_review"],
    )
    publish = replace(
        publish,
        run=partial(organize, patterns=typology()),
        parameters=fields,
        description="发布整楼概念与功能组接入。交通树 public 和 back 只用自定 ID，科室 services 用给出的组号；不提交任何逐房门。",
    )
    layout = replace(
        layout,
        run=study,
        parameters=object_schema(**BASE, organization_revision=POS, seed=REVISION),
        description="试排同版整楼构思。给随机种子。批量编译、并行局部求解、界面冲突重排与正式门表复核。",
    )
    from tools.clinical_routes import with_routes

    publish = with_routes(publish)
    grants = dict(lead=[select], topology=[consult, publish], layout=[layout], analyst=[analyst])
    active = [
        replace(
            a,
            tools=tuple(t.name for t in grants[a.name]),
            read_keys=ALL,
            prompt="group/"
            + dict(
                lead="scale_lead", layout="layers_layout", topology="layers_topology", analyst="intent_analyst"
            )[a.name],
        )
        for a in roles()
    ]
    limits.setdefault("history_bytes", 32000)
    return Runtime(
        model,
        store,
        active,
        (analyst, consult, publish, layout, select),
        artifacts=ARTIFACTS,
        load_prompt=load_prompt,
        completion_standards=STANDARDS,
        task_context=partial(status, store),
        **limits,
    )
