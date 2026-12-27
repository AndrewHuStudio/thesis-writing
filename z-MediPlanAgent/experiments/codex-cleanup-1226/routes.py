"""Read-only role audit for the frozen floor tasks and the v11 reference."""
import json
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

import networkx as nx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from layout_engine.clinical_access import role
from layout_engine.journeys import endpoint, guide, length
from layout_engine.traffic import OPENINGS
from layout_engine.validation import fingerprint, measure


def _cuts(problem, intent, plan):
    g = intent["graph"]
    if not plan:
        return None, [e | {"kind": e["type"]} for e in g["relations"]
                      if e["type"] in OPENINGS and e["level"] == "must"]
    org = intent | {"version": g["version"]}
    if org.get("area_policy") and problem == org.get("effective"):
        org.pop("area_policy")  # input is already the effective programme
    check = measure(problem, org, plan)
    verified = set(check["verified"])
    counts = Counter(d["id"] for d in plan["doors"])
    cuts = [d for d in plan["doors"] if d["id"] in verified and counts[d["id"]] == 1]
    return check, cuts


def _specialties(problem, g, protected):
    # The 46-room schedule uses only the generic 'clinical' class. Its named
    # consultation rooms and department work rooms have no subtype field.
    for room, r in problem["rooms"].items():
        if r["kind"] != "consultation" and not (r["kind"] == "clinical" and "诊室" in r["name"]):
            continue
        group = {k: v for k, v in problem["rooms"].items() if v["service"] == r["service"]}
        waiting = [k for k in group if g["nodes"][k]["kind"] == "waiting"]
        offices = [k for k, v in group.items() if k in protected and v["kind"] == "office"]
        if not offices:
            offices = [k for k, v in group.items() if k in protected
                       and v["kind"] in ("clinical", "staff_support") and v["name"].endswith("工作")]
        yield room, r["service"], waiting, offices


def _trace(plan, cells, doors):
    """Indoor witness through door centres. Window customers stop on the public side."""
    def landing(cell, door):
        # Match building_review.audit's 0.4 m approach. Two doors along one
        # wall must be joined inside the room, never along the wall centreline.
        axis = door["axis"]
        q = list(door["point"])
        q[axis] += 0.4 if plan["boxes"][cell][axis] == q[axis] else -0.4
        return q

    parts = []
    for i, cell in enumerate(cells):
        if cell.startswith(("@", "$")):
            continue
        a = landing(cell, doors[i-1]) if i else endpoint(plan, cell)
        b = landing(cell, doors[i]) if i < len(doors) else endpoint(plan, cell)
        segment = guide(plan, cell, a, b)
        if i:
            segment = [doors[i-1]["point"], *segment]
        if i < len(doors):
            segment = [*segment, doors[i]["point"]]
        parts.extend(segment[1:] if parts else segment)
    return dict(indoor_m=round(length(parts), 3), polyline=parts)


class Routes:
    def __init__(self, problem, intent, plan):
        self.g = g = intent["graph"]
        self.plan = plan
        self.check, self.cuts = _cuts(problem, intent, plan)
        self.routes = defaultdict(nx.Graph)
        self.windows = defaultdict(set)
        self.entrances = defaultdict(list)
        self.transit = {k for k, v in g["nodes"].items() if v.get("transit")}
        self.waiting = {k for k, v in g["nodes"].items() if v["kind"] == "waiting"}
        self.protected = set(intent.get("internal", [])) | {
            k for k, v in g["nodes"].items() if v["group"] == "back"}
        self.contract = problem.get("source_contract", {})
        for k, row in self.contract.get("destination_obligations", {}).items():
            if "patient" not in row["roles"]:
                self.protected.add(k)
        for e in g["relations"]:
            if e["type"] == "interface" and e["level"] == "must":
                gate = e["b"][1:]
                who = e.get("entrance_role", "patient" if gate == "main" else gate)
                self.entrances[who].append(e["b"])
        for d in self.cuts:
            for who in d["roles"]:
                end = d["b"]
                if d["kind"] == "window":
                    self.windows[who].add(end)
                    end = "$" + end
                self.routes[who].add_edge(d["a"], end, cut=d)
        self.public = self.transit & (set(self.routes["patient"]) |
                                      {k for k, v in g["nodes"].items() if v["group"] == "public"})

    def path(self, who, a, b, *, avoid=()):
        net = self.routes[who]
        allowed = (self.transit - set(avoid)) | {a, b}
        if who == "patient":
            allowed -= self.protected
        try:
            cells = nx.shortest_path(net.subgraph(allowed), a, b)
        except (nx.NodeNotFound, nx.NetworkXNoPath):
            return None
        edges = [net[u][v]["cut"] for u, v in pairwise(cells)]
        result = dict(cells=cells, cuts=[d["id"] for d in edges],
                      public_transit=[k for k in cells[1:-1] if k in self.public],
                      waiting_transit=[k for k in cells[1:-1] if k in self.waiting])
        if self.plan:
            try:
                result.update(_trace(self.plan, cells, edges))
            except (nx.NodeNotFound, nx.NetworkXNoPath):
                return None
        return result

    def gate_path(self, who, target, gates=None, *, avoid=()):
        if gates is None:
            gates = self.entrances[who]
        for gate in gates:
            edge = self.path(who, gate, target, avoid=avoid)
            if edge:
                return edge
        return None

    def clinics(self, problem):
        for k, service, waits, offices in _specialties(problem, self.g, self.protected):
            patient, staff = [], []
            for w in waits:
                patient.append(dict(wait=w, arrival=self.gate_path("patient", w),
                                    onward=self.path("patient", w, k)))
            for office in offices:
                staff.append(dict(office=office, arrival=self.gate_path("staff", office),
                                  onward=self.path("staff", office, k),
                                  no_wait=self.path("staff", office, k, avoid=self.waiting),
                                  back_arrival=self.gate_path("staff", office, avoid=self.public),
                                  back_onward=self.path("staff", office, k, avoid=self.public)))
            yield dict(room=k, department=service, patient=patient, staff=staff,
                       staff_from_gate=self.gate_path("staff", k),
                       staff_from_gate_no_wait=self.gate_path("staff", k, avoid=self.waiting),
                       final_staff_interfaces=sorted(self.routes["staff"][k])
                       if k in self.routes["staff"] else [])

    def trips(self, problem):
        for t in problem["trips"]:
            who = role(t["role"])
            stops = ["@" + t["gate"] if k == "@" else "$" + k if k in self.windows[who] else k
                     for k in t["stops"]]
            legs = [self.path(who, a, b) for a, b in pairwise(stops)]
            row = dict(brief=t, role=who, stops=stops, legs=legs, connected=all(legs))
            if self.plan and all(legs):
                row["indoor_m"] = round(sum(s["indoor_m"] for s in legs), 3)
            yield row

    def obligations(self):
        for k, row in self.contract.get("destination_obligations", {}).items():
            for who in row["roles"]:
                gates = ["@" + key for key in row["anchor_ids"][who]]
                yield dict(room=k, role=who, gates=gates, leg=self.gate_path(who, k, gates))
            if row["patient_service_window"]:
                yield dict(room=k, role="patient", terminal="service_window",
                           leg=self.gate_path("patient", "$" + k))
        for key, gate in self.contract.get("entrances", {}).items():
            if gate["role"] == "patient":
                for group in gate.get("groups", []):
                    for k in self.contract["groups"][group]:
                        if "patient" in self.contract["destination_obligations"][k]["roles"]:
                            yield dict(room=k, role="patient", dedicated=key,
                                       leg=self.gate_path("patient", k, ["@" + key]))

    def patient_exposures(self):
        net = self.routes["patient"]
        for gate in self.entrances["patient"]:
            if gate not in net:
                continue
            reachable = nx.node_connected_component(net.subgraph(self.transit | {gate}), gate)
            for k in self.protected & set(net):
                if k in reachable or set(net[k]) & reachable:
                    yield (gate, k)


def audit(problem, intent, plan=None):
    """Compare commissioned tasks and independent rear access without revising intent."""
    r = Routes(problem, intent, plan)
    clinics = list(r.clinics(problem))
    trips = list(r.trips(problem))
    obligations = list(r.obligations())
    checks = {
        "patient_via_wait": ("patient", "arrival", "onward"),
        "staff_via_office": ("staff", "arrival", "onward"),
        "staff_office_to_clinic_no_wait": ("staff", "no_wait"),
        "staff_rear_via_office": ("staff", "back_arrival", "back_onward"),
    }
    counts = {name: sum(any(all(pair[f] for f in fields) for pair in c[who]) for c in clinics)
              for name, (who, *fields) in checks.items()}
    counts.update(clinics=len(clinics), staff_from_gate=sum(bool(c["staff_from_gate"]) for c in clinics),
                  staff_gate_no_wait=sum(bool(c["staff_from_gate_no_wait"]) for c in clinics))
    role_counts = {}
    for who in ("patient", "staff", "logistics", "waste"):
        tasks = [t for t in trips if t["role"] == who]
        dest = [o for o in obligations if o["role"] == who]
        role_counts[who] = dict(trips=len(tasks), connected_trips=sum(t["connected"] for t in tasks),
                                obligations=len(dest), reached=sum(bool(o["leg"]) for o in dest))
    scope = "must_opening_topology_only"
    if r.check:
        scope = "verified_cuts_review_failed" if r.check["errors"] else "verified_cuts"
    return dict(scope=scope, graph_id=fingerprint(r.g), variant=intent.get("variant"),
                plan_id=r.check["plan_id"] if r.check else None,
                review_errors=r.check["errors"] if r.check else None,
                entrance_cuts={d["id"]: {k: d[k] for k in ("a", "b", "point", "width", "roles")}
                               for d in r.cuts if d["kind"] == "interface"} if plan else None,
                cut_centres={d["id"]: d["point"] for d in r.cuts} if plan else None,
                counts=counts, roles=role_counts, patient_controlled_exposure=sorted(r.patient_exposures()),
                clinics=clinics, trips=trips, obligations=obligations)


def main():
    sys.path.insert(0, str(HERE.parent / "codex-layout-independent-1226"))
    from inventory import inputs
    from replay import ACCEPTANCE, save, source, digest

    cases = {}
    for n in (46, 80, 193):
        frozen, args = source(n)
        p, d = inputs(n)
        cases[str(n)] = audit(p, d) | dict(input_sha256=digest([frozen, args]))
    cases["46_variant1"] = audit(*inputs(46, 1))
    base = HERE.parent / "local-prior-v11"
    d = json.loads((base / "phase1_seed43/contract.json").read_bytes())["compiled"]
    p, _ = inputs(46)
    plans = json.loads((base / "zero_final_audit.json").read_bytes())
    assert plans[0]["plan"] == json.loads((base / "representative.json").read_bytes())["plan"]
    for i, row in enumerate(plans):
        cases[f"v11_{i}"] = audit(p, d, row["plan"])
    for key, item in cases.items():
        print(key, item["scope"], item["counts"], item["roles"], item["patient_controlled_exposure"])
    save(ACCEPTANCE / HERE.name / "routes.json", dict(
        scope="New tasks without coordinates use must openings as a topology upper bound only. "
              "Only v11 uses measured door centres. $ is a window terminal. "
              "Polyline lengths are indoor witnesses, not shortest physical distances or clearance approval.",
        staff_rear="Staff gate to department office and office to consultation without patient transit. "
                   "A diagnostic, no imposed door count or alteration of binding topology.",
        cases=cases))


if __name__ == "__main__":
    main()
