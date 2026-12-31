"""Local Layout experiments. The signed solve_layout tool continues to call the rectangle baseline."""
from collections import Counter
from math import ceil

from services.geometry.fabric import fit_regions, metres
from services.geometry.inputs import read, require, Unsupported
from services.geometry.precheck import check_area, conflicting_contacts, organization_conflict
from services.geometry.regions import outdoor_record
from services.geometry.verification import inspect
from .domains import domains, pitches_for, variables
from .local_fabric import extend
from .propagation import (capacity_shortage, contact_capacity, opening_lengths, proof_persists, square_capacity,
                          unsupported_court, unsupported_void, wall_capacity)
from .search import ATTEMPTS, WORK_LIMIT, can_descend, search as contact_search
from .variable import variable_domains


class Exhausted(Exception):
    pass


class ReplayFailure(Exception):
    """A constructed witness failed a check that the search had already accepted."""


def contact_trial(problem, m):
    """Use part of one common budget. Keep the unused trials for other representations."""
    budget = m["attempt_limit"]
    limit = budget//2 if budget >= 2*len(problem.rooms) else budget
    evidence = dict(strategy="contact")
    geometry = contact_search(problem, evidence, attempt_limit=limit)
    m["trials"].append(evidence)
    for key in ("attempts", "work", "deepest_placed"):
        m[key] = evidence[key]
    m["rejected"].update(evidence["rejected"])
    if evidence.get("work_exhausted"):
        raise Exhausted("room_budget")
    if geometry is None:
        return None
    try:
        receipt, measured = inspect(problem, geometry)
    except ValueError as exc:
        raise ReplayFailure(str(exc)) from exc
    return dict(id=receipt["candidate_id"], geometry=geometry, receipt=receipt), measured


def materialize(problem, placed, fittings):
    def polygon(key):
        return [metres(p) for p in placed[key].region.polygon]

    rooms = [dict(id=r, polygon=polygon(r)) for r in problem.rooms]
    outside = [outdoor_record(problem, k, polygon(k)) for k in sorted(placed.keys()-problem.rooms.keys())]
    return dict(units="m", representation="orthogonal", rooms=rooms, outdoor=outside, **fittings)


def trials(problem, pitches, finished):
    """Interleave meshes and connected sizes. Exhaustion has no force outside the sampled domains."""
    options = iter(pitches or pitches_for(problem))
    active = []
    while True:
        step = next(options, None)
        if step:
            unit = step[0] * step[1]
            minimum = max(ceil(r.minimum / unit) for r in problem.rooms.values())
            maximum = max(int(r.maximum // unit) for r in problem.rooms.values())
            if all(ceil(r.minimum / unit) <= r.maximum // unit for r in problem.rooms.values()):
                active.append((step, minimum, maximum))
            else:
                yield step, 0
        if not active and step is None:
            return
        next_pass = []
        for step, depth, maximum in reversed(active):
            if tuple(step) in finished:
                continue
            yield step, depth
            if problem.outdoor or depth < maximum:
                next_pass.append((step, depth+1, maximum))
        active = list(reversed(next_pass))


def plans(problem, pitches, finished, adaptive):
    """Interleave two representations. Explicit uniform pitches isolate a mesh comparison."""
    uniform = trials(problem, pitches, finished)
    if not adaptive or pitches:
        for step, depth in uniform:
            yield "uniform", step, depth
        return
    variable = ((axis, x) for x, y in pitches_for(problem) if x == y for axis in (0, 1))
    # With one area/width family, exhaust the cheap equal-cell shapes first. The
    # four-way wall proof in particular calls for more cells, not denser wall stations.
    families = {(room.minimum, room.maximum, room.min_side) for room in problem.rooms.values()}
    if len(families) == 1 and not problem.outdoor:
        for step, depth in uniform:
            yield "uniform", step, depth
        for axis, pitch in variable:
            yield "variable", axis, pitch
        return
    while True:
        fixed = next(uniform, None)
        movable = next(variable, None)
        if not fixed and not movable:
            return
        if fixed:
            yield "uniform", *fixed
        if movable:
            yield "variable", *movable


class Search:
    def __init__(self, problem, measures, faces):
        self.problem = problem
        values = variables(problem)
        self.m = measures
        self.choices = {}
        self.adaptive = measures["method"] in ("adaptive", "auto")
        self.propagate = self.adaptive or measures["method"] == "propagate"
        self.opening_lengths = opening_lengths(problem) if self.adaptive else {}
        self.courts = {k for k in values if type(k) is tuple and problem.outdoor[k[0]]["kind"] == "courtyard"}
        self.adjacent = {k: set() for k in values}
        self.entries = {e["room"] for e in problem.entries}
        self.membership = dict(problem.membership)
        self.faces = {}
        self.add_faces(faces)
        for link in problem.links:
            if link["kind"] != "indirect":
                a, b = link["a"], link["b"]
                self.adjacent[a].add(b)
                self.adjacent[b].add(a)

    def add_faces(self, faces):
        for i, j, rid, *limit in faces:
            self.adjacent[i, j].add(rid)
            self.adjacent[rid].add((i, j))
            length = max(self.faces.get((i, j, rid), 1), limit[0] if limit else 1)
            self.faces[i, j, rid] = length
            self.opening_lengths[frozenset(((i,j), rid))] = length

    def charge(self, work):
        if self.m["work"] + work > WORK_LIMIT:
            raise Exhausted("room_budget")
        self.m["work"] += work

    def blocked(self, key, choice, changed):
        for k in changed:
            other = self.choices[k]
            if choice.cells & other.cells:
                return "overlap", k
            touching = bool(choice.fringe & other.cells)
            if k in self.adjacent[key] and not touching:
                return "interfaces", k
            if touching and (length := self.opening_lengths.get(frozenset((key, k)))):
                if not any(b-a >= length for _, _, a, b in choice.region.interfaces(other.region)):
                    return "opening_length", k
            if touching and type(k) is tuple and type(key) is tuple and (key in self.courts or k in self.courts):
                return "courtyard_enclosure", k
        return None

    def trial(self, key, supports):
        placed = self.choices
        rooms = {r: c.region for r, c in placed.items() if r in self.problem.rooms}
        self.charge(len(placed)**2)
        branch = None
        if self.adaptive and len(placed) < len(self.values) and self.m["trials"][-1]["strategy"] == "variable":
            branch, issue = extend(self.problem, rooms, supports, key)
            if branch is not None:
                self.m["local_checks"] += 1
        else:
            fittings, issue = fit_regions(self.problem, rooms, charge=self.charge)
        if issue:
            return None, issue, None
        self.m["deepest_placed"] = max(self.m["deepest_placed"], len(rooms))
        if len(placed) < len(self.values):
            return None, None, branch
        geometry = materialize(self.problem, placed, fittings)
        try:
            receipt, measured = inspect(self.problem, geometry)
        except Unsupported:
            raise
        except ValueError as exc:
            # These are whole-floor constraints first evaluated on a complete partition.
            if str(exc) in ("courtyard_enclosure", "unassigned_void"):
                return None, str(exc), None
            raise ReplayFailure(str(exc)) from exc
        candidate = dict(id=receipt["candidate_id"], geometry=geometry, receipt=receipt)
        exposure = {(s["requirement"], s["instance"], rid): length
                    for s in measured["partition"]["outdoor"] for rid, length in s["longest_face_mm"].items()}
        if any(exposure.get(k, 0) < length for k, length in self.faces.items()):
            raise ReplayFailure("outdoor_interface")
        return (candidate, measured), None, None

    def narrow(self, remaining, changed):
        """An eliminated choice needs one sufficient blocker. Keep their union for each domain."""
        reduced = {}
        filtered = {}
        for key, (values, causes) in remaining.items():
            # Equal room domains share the geometric elimination, not the reasons
            # accumulated along their separate dependency chains.
            signature = (id(values), key in self.courts, isinstance(key, str),
                         tuple((k in self.adjacent[key], self.opening_lengths.get(frozenset((key,k))))
                               for k in changed))
            if signature in filtered:
                live, blockers = filtered[signature]
                reduced[key] = live, causes | blockers
                continue
            self.charge(len(values) * len(changed))
            live = []
            blockers = set()
            for value in values:
                conflict = self.blocked(key, value, changed)
                if conflict:
                    blockers.add(conflict[1])
                    self.m["pruned"] += 1
                    self.m["exclusions"][conflict[0]] += 1
                else:
                    live.append(value)
            filtered[signature] = live, blockers
            blockers = causes | blockers
            if not live:
                self.m["events"].append(dict(empty=key, blockers=[k for k in self.choices if k in blockers]))
                return {}, blockers
            reduced[key] = live, blockers
        return reduced, None

    def run(self, fixed=None):
        self.choices = dict(fixed or {})
        pending = {k: (v, set()) for k, v in self.values.items() if k not in self.choices}
        return self.descend(pending, tuple(self.choices))

    def rearrange(self, faces):
        """Release outdoor choices first. Only conflicts can unfreeze additional choices."""
        prior = self.choices.copy()
        self.add_faces(faces)
        moving = {(face[0], face[1]) for face in faces}
        while True:
            fixed = {k: choice for k, choice in prior.items() if k not in moving}
            log = dict(start=self.m["attempts"], fixed=len(fixed),
                       released=[k for k in prior if k in moving])
            self.m["repair"].append(log)
            result, conflict = self.run(fixed)
            log["end"] = self.m["attempts"]
            if result:
                log["changed"] = [k for k in prior if prior[k].cells != self.choices[k].cells]
                return result
            log["blockers"] = [k for k in fixed if k in conflict]
            if not log["blockers"]:
                return None
            moving.update(log["blockers"])

    def descend(self, remaining, changed, supports=None):
        placed = self.choices
        if self.propagate and changed:
            remaining, failure = self.narrow(remaining, changed)
            if failure is not None:
                return None, failure
            if self.adaptive and (owners := capacity_shortage(remaining, self.charge)):
                self.m["events"].append(dict(capacity=owners, blockers=list(placed)))
                self.m["exclusions"]["capacity"] += 1
                return None, set(placed)
            if self.adaptive and (count := unsupported_court(placed, self.courts, remaining, self.charge)):
                self.m["events"].append(dict(uncovered=count, blockers=list(placed)))
                self.m["exclusions"]["court_coverage"] += 1
                return None, set(placed)
            if self.adaptive and (count := unsupported_void(placed, self.courts, remaining, self.charge)):
                self.m["events"].append(dict(unfillable_cells=count, blockers=list(placed)))
                self.m["exclusions"]["unassigned_void"] += 1
                return None, set(placed)

        def priority(k):
            touching = self.adjacent[k] & placed.keys()
            # Resolve declared cross-group edges early. Membership adds no new connection.
            cross = 0
            if self.adaptive and k in self.membership:
                cross = sum(self.membership[n] != self.membership[k] for n in touching if n in self.membership)
            return (k not in self.courts, -len(touching), k not in self.entries, len(remaining[k][0]), -cross)

        key = min(remaining, key=priority)
        values, reasons = remaining[key]
        if self.adaptive and self.m["trials"][-1]["strategy"] == "variable" and placed:
            occupied = {p for r,v in placed.items() if r in self.problem.rooms for p in v.region.polygon}
            # Reuse real junctions first. Every other slide stays in the domain.
            values = sorted(values, key=lambda v: sum(p not in occupied for p in v.region.polygon))
        following = {k: v for k, v in remaining.items() if k != key}
        blockers = set(reasons)
        for index, choice in enumerate(values):
            if self.m["attempts"] >= self.m["attempt_limit"]:
                raise Exhausted("attempt_limit")
            self.m["attempts"] += 1
            event = dict(key=key, option=index)
            self.m["events"].append(event)
            if not self.propagate and (conflict := self.blocked(key, choice, placed)):
                self.m["rejected"][conflict[0]] += 1
                blockers.add(conflict[1])
                event.update(issue=conflict[0], blocker=conflict[1])
                continue
            placed[key] = choice
            answer, issue, branch = self.trial(key, supports)
            if issue:
                self.m["rejected"][issue] += 1
                event["issue"] = issue
                # Multi-wall, support, approach or final verification failure. No smaller proof.
                blockers.update(placed)
            elif answer:
                return answer, set()
            else:
                found, conflict = self.descend(following, (key,), branch)
                if found:
                    return found, set()
                event["backtrack"] = [k for k in placed if k in conflict]
                if self.propagate and key not in conflict:
                    self.m["jumps"] += 1
                    event["skipped"] = True
                    del placed[key]
                    return None, conflict
                blockers.update(conflict)
            del placed[key]
        blockers.discard(key)
        return None, blockers


def explore(*, site, brief, topology, method="partition", pitches=(), attempt_limit=ATTEMPTS,
            faces=(), revise=()):
    """Alternative methods use only this input revision. Pitches are pairs of millimetres."""
    m = dict(method=method, attempts=0, attempt_limit=attempt_limit, work=0, work_limit=WORK_LIMIT, local_checks=0,
             deepest_placed=0, rejected=Counter(), trials=[], events=[], pruned=0, jumps=0, exclusions=Counter())

    def fail(status, code, owner="Layout", **details):
        return dict(status=status, candidates=[], measurements=m, conflicts=[dict(code=code, owner=owner, **details)])

    def success(strategy, candidate, measured):
        groups = dict(problem.membership)
        crossings = [row for row in measured["shared_walls"] if groups[row["a"]] != groups[row["b"]]]
        m.update(measured, strategy=strategy, group_interfaces=crossings)
        return dict(status="feasible", candidates=[candidate], conflicts=[], measurements=m)

    try:
        require(method in ("partition", "propagate", "adaptive", "auto"), "method")
        require(type(attempt_limit) is int and 0 < attempt_limit <= ATTEMPTS, "attempt_limit")
        require(type(pitches) in (list, tuple) and all(type(t) in (list, tuple) and len(t) == 2
                and all(type(v) is int and 0 < v <= 10**12 for v in t) for t in pitches), "pitches")
        problem = read(site, brief, topology)
        require(type(faces) in (tuple, list) and type(revise) in (tuple, list), "faces")
        for face in (*faces, *revise):
            require(type(face) in (tuple, list) and len(face) in (3,4), "faces")
            i, j, rid, *minimum = face
            require(not minimum or type(minimum[0]) is int and minimum[0] > 0, "frontage_mm")
            require(type(i) is int and type(j) is int and 0 <= i < len(problem.outdoor)
                    and 0 <= j < problem.outdoor[i]["count"] and type(rid) is str and rid in problem.rooms, "faces")
        m["input_digest"] = problem.revision
        area, conflict = check_area(problem)
        m.update(area)
        if conflict:
            return fail("infeasible", **conflict)
        # A four-box contact proof is inapplicable here. Keep all graph and access checks.
        conflict = organization_conflict(problem, single_box=False)
        if conflict:
            return fail("infeasible", **conflict)
        if not can_descend(len(problem.rooms) + sum(s["count"] for s in problem.outdoor)):
            return fail("unknown", "room_budget")
        finished = set()
        m.update(faces=list(faces), revise=list(revise), repair=[])
        adaptive = method in ("adaptive", "auto")
        if adaptive and (issue := square_capacity(problem) or wall_capacity(problem)):
            return fail("unknown", **issue)
        if method == "auto" and not pitches:
            if problem.outdoor:
                m["dispatch"] = "outdoor_partition"
            elif conflicting_contacts(problem.links):
                m["dispatch"] = "non_rectangular_contacts"
            else:
                m["dispatch"] = "contact_then_partition"
                if found := contact_trial(problem, m):
                    return success("contact", *found)
        for strategy, step, depth in plans(problem, pitches, finished, adaptive):
            if m["attempts"] >= attempt_limit:
                raise Exhausted("attempt_limit")
            item = dict(strategy=strategy, start=m["attempts"])
            m["trials"].append(item)
            search = Search(problem, m, faces)
            if strategy == "variable":
                values = variable_domains(problem, step, depth, search.charge, item)
            else:
                item.update(pitch_mm=list(step), depth=depth)
                values, extent = domains(problem, step, depth, search.charge, item) if depth else ({}, 0)
                if depth >= extent:
                    finished.add(tuple(step))
            if not values or not all(values.values()):
                m["attempts"] += 1
                m["rejected"]["empty_domain"] += 1
                item["empty"] = [k for k, domain in values.items() if not domain]
                continue
            if search.adaptive and (proof := contact_capacity(values, search.adjacent, search.courts)):
                item["proof"] = proof
                m["attempts"] += 1
                m["rejected"][proof["code"]] += 1
                if strategy == "uniform" and proof_persists(problem, step, proof, item["indoor_cells"]):
                    finished.add(tuple(step))
                continue
            search.values = values
            found, _ = search.run()
            if found and revise:
                m["initial_candidate_id"] = found[0]["id"]
                found = search.rearrange(revise)
                # Any subsequent mesh must meet the new intent from its first trial.
                faces = (*faces, *revise)
                revise = ()
            if found:
                return success(strategy, *found)
        return fail("unknown", "no_verified_placement")
    except Exhausted as exc:
        return fail("unknown", str(exc))
    except ReplayFailure as exc:
        return fail("unknown", "verification_failed", check=str(exc))
    except Unsupported as exc:
        return fail("unknown", str(exc), category="representation")
    except ValueError as exc:
        return fail("invalid", str(exc))
