"""Bind layout addresses to typed roles, public nodes and current verified studies."""

from jsonschema import Draft202012Validator

from experiments.whole.live import project
from tools.architect import scope_trials
from tools.group_brief import ORG, STUDY
from tools.group_design import GENERATE, SELECT
from tools.spatial_design import tools


def test_role_choices_exclude_drafts_from_another_revision():
    class Sample:
        def read(self, keys):
            return {"project": (1, project("S"))}

    bank = {t.name: t for t in tools(Sample())}
    reg = bank.copy()
    intent = {"centres": [{"id": "FOY"}], "attach": {"W1": "FOY"}}
    trials = [{"errors": ["UNKNOWN"]}, {"errors": []}]
    versions = {ORG: (2, {"intent": intent}, False), STUDY: (3, {"trials": trials}, False)}
    scope_trials(reg, versions)
    schema = reg[GENERATE.name].parameters["properties"]["controls"]
    validator = Draft202012Validator(schema)
    control = {
        "axes": {},
        "bias": {"W1": "N"},
        "depth": 4.0,
        "clearance": 3,
        "pitch": 7,
        "court": 5,
        "seed": 23,
    }
    assert validator.is_valid([control])
    assert not validator.is_valid([control | {"axes": {"W1": "NS"}}])
    reopen = {"mode": "coordinate", "candidate": 2, "from_study": 3}
    assert validator.is_valid([reopen])
    assert not validator.is_valid([reopen | {"candidate": 1}])
    assert not validator.is_valid([reopen | {"from_study": 1}])
    assert reg[SELECT.name].parameters["properties"]["candidate"] == {"enum": [2]}
    reg = bank.copy()
    versions[STUDY] = (3, {"trials": trials}, True)
    scope_trials(reg, versions)
    fresh = Draft202012Validator(reg[GENERATE.name].parameters["properties"]["controls"])
    assert fresh.is_valid([control]) and not fresh.is_valid([reopen])


def test_retain_valid_earlier_tradeoffs_even_if_there_are_six_new_candidates():
    from tools.architect import retain_options

    trials = [{"metrics": {"plan_id": i}, "errors": []} for i in range(6)]
    old = {
        "trials": [{"metrics": {"plan_id": j}, "errors": []} for j in range(6, 10)],
        "evaluations": [
            {"mismatches": g, "unassigned_m2": a, "patient_m": p, "work_via_wait": w, "crossing_pairs": q}
            for g, a, p, w, q in [
                (2, 118, 183, 9, 14),
                (0, 58, 134, 8, 10),
                (0, 8, 128, 9, 12),
                (0, 139, 122, 9, 11),
            ]
        ],
    }
    retain_options(trials, old, 1)
    assert [r["retained"] for r in trials[6:]] == [[1, 3], [1, 4], [1, 2]]
    assert len(trials) == 9 and "retained" not in old["trials"][2]


def test_align_both_sides_of_a_strip_without_crossing_an_unrelated_room():
    from layout_engine.coordination import seam_contacts

    boxes = {"A": [0, 0, 3, 6], "B": [4, 0, 7, 3], "C": [4, 3, 7, 6], "D": [8, 0, 9, 5]}
    v = {
        "spaces": list(boxes),
        "bounds": [3, 0, 4, 6],
        "outline": [[3, 0], [4, 0], [4, 6], [3, 6]],
        "holes": [],
    }
    assert seam_contacts(v, boxes) == [["A", "B"], ["A", "C"]]
    assert seam_contacts(v, {k: [y, x, b, a] for k, (x, y, a, b) in boxes.items()}) == []
    v["outline"] = [[y, x] for x, y in v["outline"]]
    v["bounds"] = [0, 3, 6, 4]
    assert seam_contacts(v, {k: [y, x, b, a] for k, (x, y, a, b) in boxes.items()}) == [
        ["A", "B"],
        ["A", "C"],
    ]


def test_boundary_option_keeps_the_original_and_ignores_misassigned_gates(monkeypatch):
    from tools.architect import boundary_alternative

    def trial(id_, gap, miss):
        return {
            "errors": [],
            "metrics": {"plan_id": id_},
            "proof": {"boundary": {"unassigned_m2": gap, "voids": [gap] if gap else []}, "mismatches": miss},
        }

    draft = trial("original", 6, {})
    rows = [trial("wrong", 1, {"waste": "lobby"}), draft]

    def fix(_p, _o, current, c):
        assert current is draft and c == {"mode": "coordinate", "from_study": 3, "candidate": 2}
        return trial("after", 0, {})

    monkeypatch.setattr("tools.draft.refine_current", fix)
    boundary_alternative({}, {}, rows, 3)
    assert len(rows) == 3 and rows[2]["coordinated_from"] == 2 and rows[1] is draft
    boundary_alternative({}, {}, rows, 3)
    assert len(rows) == 3


def test_a_public_split_that_lands_in_the_lobby_is_revisable_but_not_deliverable():
    from tools.architect import scope_trials
    from tools.group_design import SELECT

    miss = {"proof": {"mismatches": {"split:clinic": {"target": "W1", "space": "$hall"}}}, "errors": []}
    versions = {ORG: (0, None, False), STUDY: (1, {"trials": [miss]}, False)}
    available = {SELECT.name: SELECT}
    scope_trials(available, versions)
    assert SELECT.name not in available


def test_landing_may_use_a_recess_but_cannot_open_into_another_room():
    from ortools.sat.python import cp_model as cp

    from layout_engine.service_faces import reserve_landing

    def solve(with_open_face, public=False, screen=False):
        m = cp.CpModel()
        intervals = [[], []]
        walls = [[0, 0, 40, 120], [80, 0, 120, 120], [40, 0, 80, 40], [40, 80, 80, 120]]
        if screen:
            walls.append([0, 20, 10, 100])
        for wall in walls[1:] if with_open_face else walls:
            for i in (0, 1):
                intervals[i].append(m.new_fixed_size_interval_var(wall[i], wall[i + 2] - wall[i], ""))
        reserve_landing(m, [40, 40, 80, 80], intervals, [120, 120], public=public)
        m.add_no_overlap_2d(*intervals)
        return cp.CpSolver().solve(m)

    assert solve(False) == cp.INFEASIBLE
    assert solve(True) == cp.OPTIMAL
    assert solve(True, public=True) == cp.OPTIMAL
    assert solve(True, public=True, screen=True) == cp.INFEASIBLE
