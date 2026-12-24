"""Necessary rectangle contacts for failed structured reservations, never a source of plans."""
from itertools import combinations
from math import ceil, floor
from ortools.sat.python import cp_model as cp

from .floor_concept import compile_mass
from .handoff11 import strip
from .orthogonal import separate, contact
from .site import anchors, approach_face, domain
from .validation import fingerprint


class InterfaceProof:
    """Project out leaves. Remaining contacts, order, and open strips are necessary.

    Ordinal mode uses only strict inequalities and equality. Rank-compressing the
    endpoints of any solution and the gate centres preserves every predicate.
    Metric mode tests single-room guide bounds, never asserts a clinical limit.
    """

    def __init__(self, d):
        self.c = c = d["concept"]
        p = d["effective"]
        g, self.spans, self.units = compile_mass(d["graph"], d["sizes"], c)
        self.spec = spec = c["form"]["spec"]
        self.orders = {"order/" + a + "/" + b: (a, b, j) for a, b, j in spec.get("before", [])}
        self.outdoors = {
            "strip/" + q["node"] + "/" + str(q["side"]): q for q in c.get("exterior_uses", [])
            if q["use"] != "unprogrammed"
        }
        edges = g["relations"]
        roots = {k for a, b, _ in self.orders.values() for k in (a, b)}
        while True:
            degree = {}
            for e in edges:
                for k in (e["a"], e["b"]):
                    if not k.startswith("@"):
                        degree[k] = degree.get(k, 0) + 1
            leaves = {k for k, n in degree.items() if n == 1 and k not in roots}
            if not leaves:
                break
            edges = [e for e in edges if e["a"] not in leaves and e["b"] not in leaves]
        self.nodes = sorted(roots | set(degree))
        self.edges = {e["id"]: e for e in edges}
        self.points = anchors(p)
        self.directions = {k: approach_face(p, k) for k in self.points}
        self.drift = 175 if p["commission09"]["beds"] else 90
        bounds = domain(p).bounds
        self.top = max(round(10 * v) for v in bounds[2:])
        self.lo = min(0, *(round(10 * v) for v in bounds[:2]))
        self.caps = {}
        for k in self.nodes:
            if len(self.units.get(k, ())) == 1:
                s = self.spans[k]
                self.caps[k] = 2 + floor(100 * s["cap"] + 1e-7) // ceil(10 * s["short"] - 1e-7)

    def controls(self, metric):
        keys = list(self.edges) + list(self.orders) + [
            k for k, row in self.outdoors.items() if row["node"] in self.nodes
        ]
        if metric:
            keys += ["arrival", "short"] + ["envelope/" + k for k in self.caps]
            keys += ["wing/" + a for a, _, _ in self.spec.get("plate", []) if a in self.nodes]
        return list(dict.fromkeys(keys))

    def check(self, active, metric, budget):
        m = cp.CpModel()
        lo = self.lo if metric else 0
        hi = self.top if metric else 2 * len(self.nodes) + len(self.points) + 1

        def var(k):
            return m.new_int_var(lo, hi, k)

        rect = {k: [var(k) for _ in range(4)] for k in self.nodes}
        for k, r in rect.items():
            for j in (0, 1):
                w = r[j + 2] - r[j]
                m.add(w >= (ceil(self.spans[k]["short"] * 10 - 1e-7) + 2 if "short" in active else 1))
                if "envelope/" + k in active:
                    m.add(w <= self.caps[k])
        for x, y in combinations(rect.values(), 2):
            separate(m, [u[j + 2] <= v[j] for j in (0, 1) for u, v in ((x, y), (y, x))])
        gates = {}
        for key, e in self.edges.items():
            if key not in active:
                continue
            a, b = e["a"], e["b"]
            x = rect[a]
            if e["type"] == "interface":
                gate = b[1:]
                i = self.directions[gate]
                j = 1 - i % 2
                u = gates[gate] = var(key)
                pad = ceil(e.get("width", 1.1) * 5) + (11 if gate == "main" else 6) if metric else 1
                m.add(u >= x[j] + pad)
                m.add(u <= x[j + 2] - pad)
                for k, y in rect.items():
                    if k != a:
                        separate(m, [y[i] >= x[i] if i < 2 else y[i] <= x[i],
                                     y[j + 2] <= u - pad, y[j] >= u + pad])
                if "arrival" in active:
                    t = self.points[gate][j] * 10
                    m.add_linear_constraint(u, ceil(t - self.drift - 1e-7), floor(t + self.drift + 1e-7))
            elif metric:
                contact(m, e, rect, {}, [hi, hi], {}, [], 1)
            else:
                y = rect[b]
                options = []
                for i in range(4):
                    j = 1 - i % 2
                    flag = m.new_bool_var("")
                    options.append(flag)
                    for pred in (x[i] == y[(i + 2) % 4], x[j + 2] > y[j], y[j + 2] > x[j]):
                        m.add(pred).only_enforce_if(flag)
                m.add_bool_or(options)
        for side in set(self.directions.values()):
            j = 1 - side % 2
            keys = [k for k in self.points if k in gates and self.directions[k] == side]
            keys.sort(key=lambda k: self.points[k][j])
            for a, b in zip(keys, keys[1:]):
                m.add(gates[a] + (55 if metric else 1) <= gates[b])
        for key, (a, b, j) in self.orders.items():
            if key in active:
                m.add(rect[a][j + 2] <= rect[b][j])
        for key, q in self.outdoors.items():
            if key not in active:
                continue
            a = q["node"]
            x = strip(rect[a], q) if metric else list(rect[a])
            if not metric:
                i = q["side"]
                x[(i + 2) % 4] = x[i]
                x[i] += -1 if i < 2 else 1
            for k, y in rect.items():
                if k != a:
                    separate(m, [u[j + 2] <= v[j] for j in (0, 1) for u, v in ((x, y), (y, x))])
        for a, j, n in self.spec.get("plate", []):
            if "wing/" + a in active:
                dep = round(n * self.c["pitch"] * 10)
                for r in rect.values():
                    m.add(r[j + 2] <= rect[a][j + 2] + dep)
                    m.add(r[j] >= rect[a][j] - dep)
        s = cp.CpSolver()
        s.parameters.num_search_workers = 1
        s.parameters.linearization_level = 0
        s.parameters.max_deterministic_time = budget
        status = s.solve(m)
        return s.status_name(status), s.response_proto.deterministic_time


def explain(d, total=1.5):
    # Independent diagnostic budget. No assignment is returned to the solver.
    problem = InterfaceProof(d)
    if not 2 <= len(problem.nodes) <= 24:
        return None
    for metric in (False, True):
        keys = problem.controls(metric)
        status, used = problem.check(keys, metric, min(.48, total))
        total -= used
        if status != "INFEASIBLE":
            continue
        # Bound work. UNKNOWN never justifies removing a predicate.
        order = sorted(keys, key=lambda k: (k in problem.edges, k))
        for k in order[:36]:
            if total < .03:
                break
            reduced = [a for a in keys if a != k]
            status, used = problem.check(reduced, metric, min(.16, total))
            total -= used
            if status == "INFEASIBLE":
                keys = reduced
        links = [k for k in keys if k in problem.edges]
        controls = [k for k in keys if k not in problem.edges]
        ids = sorted({problem.edges[k][u] for k in links for u in ("a", "b")})
        caps = [dict(unit=k, room=problem.units[k][0], max_m=mx / 10)
                for k, mx in problem.caps.items() if "envelope/" + k in keys]
        return dict(
            status="INFEASIBLE", model="metric_guide" if metric else "ordinal_contact",
            scope="原矩形预留的必要条件子集，不代表任务书无解", nodes=ids, relations=links,
            graph=fingerprint(d["graph"]), controls=controls, guide_limits=caps,
            reason=("公共段排序、接触、受控来向与保护带不能同时成立，未使用房间面积或柱跨。"
                    if not metric else "含尺寸的预留约束组合无解。单间包络是求解估计，不能当医疗净面积上限。"),
            editable=[k for k in controls if k.startswith(("order/", "wing/"))],
            owner="Topology 调整排序或分配，室外用途变更须复核。Layout 复核估算包络。",
            immutable=["角色隔离", "功能与设备下限", "基址", "必要通行"],
        )
    return None


def annotate(d, report, organization, binding):
    """A certified projection conflict applies only to the *original* guide."""
    coarse = report["coarse"]
    primary = coarse.get("envelope_trial", coarse)
    if primary["status"] != "INFEASIBLE" or "form" not in d["concept"]:
        return
    f = report["feedback"]
    struct = f["structure"]
    proof = explain(d)
    struct.update(organization_revision=organization, binding=binding,
                  envelope_status=primary["status"], final_reservation=coarse["status"])
    if not proof:
        struct["diagnosis"] = "未能提取必要条件冲突。inspect 只反映负荷，不是不可行证明。"
        return
    proof["organization_revision"] = organization
    links = set(proof["relations"])
    proof["rooms"] = sorted({
        k for e in d["graph"]["relations"] if e["id"] in links
        for k in (e["a"], e["b"]) if k in d["effective"]["rooms"]
    })
    struct["conflicts"].append(proof)
    struct["diagnosis"] = "原预留子集已证互斥。若另列 UNKNOWN，只表示单间复核限时未决。"
    f["relations"] = [
        [e["id"], e["a"], e["type"], e["b"]]
        for e in d["graph"]["relations"] if e["id"] in links
    ]
    f["advice"] = (
        "按结构回执核对 order 的端到端先后与室外保护，优先复核跨公共及受控两侧的房间。"
        "wings 限制整层，depth 只限服务组。若有 guide_limits，先查估算上界。"
        "保留必要通路、污物隔离与前场。每次只调整经过授权的分配或排序，再试排。"
    )
    f["hypothesis"] = "conflicts 标注原预留约束的联合证明，单项不一定必要。inspect 是负荷提示。"
