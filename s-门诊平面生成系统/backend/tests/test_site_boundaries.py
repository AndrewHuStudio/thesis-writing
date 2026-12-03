import json
from pathlib import Path
import unittest

from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from domain.site_layout import footprint
from integrations.resources import read_vocabulary
from orchestration.generation_request import generation_input, generation_report
from orchestration.topology_request import topology_request
from orchestration.workflow import build_graph

from agents.requirements.floor_composition import empty_draft, with_site
from domain.inputs import DesignError
from domain.topology_input import normalize_site


LAND = [[100, 200], [140, 200], [140, 230], [100, 230], [100, 200]]
SETBACK = [[104, 204], [133, 204], [133, 220], [119, 220], [119, 226], [104, 226], [104, 204]]


class SiteBoundaryTests(unittest.TestCase):
    def test_requirements_preserve_site_areas_without_setting_a_floor_area(self):
        draft = empty_draft()
        geometry, measured = with_site(draft, dict(explicit_boundary_roles=True, site_redline=LAND,
                                                   building_setback=SETBACK))
        self.assertEqual(geometry["site_area_m2"], 1200)
        self.assertEqual(geometry["buildable_area_m2"], 554)
        self.assertIsNone(measured)
        self.assertIsNone(draft["site"]["footprint"])
        self.assertEqual(draft["site"]["setback"]["ring_m"], SETBACK)

    def test_topology_rejects_setback_outside_the_site(self):
        with self.assertRaisesRegex(DesignError, "退线"):
            normalize_site(dict(redline=SETBACK, setback=LAND))

    def test_union_preserves_courtyard_recess_and_detached_space(self):
        pieces = [box(0, 0, 1, 4), box(3, 0, 4, 4), box(1, 3, 3, 4), box(4, 0, 5, 1), box(7, 0, 8, 1)]
        corridor = box(1, 0, 3, 1)
        result = footprint({str(i): list(p.exterior.coords) for i, p in enumerate(pieces)}, list(corridor.exterior.coords))
        polygons = [Polygon(p["exterior"], p["holes"]) for p in result["polygons"]]
        self.assertEqual(len(polygons), 2)
        self.assertEqual(sum(len(p.interiors) for p in polygons), 1)
        self.assertTrue(unary_union(polygons).equals(unary_union([*pieces, corridor])))
        self.assertEqual(result["area_m2"], 14)

    def test_selected_topology_generates_inside_the_current_site_limits(self):
        case = json.loads((Path(__file__).resolve().parents[1] / "examples/outpatient_topology.json").read_text("utf-8"))["input"]
        for setback in (None, SETBACK):
            with self.subTest(setback=bool(setback)):
                site = dict(redline=LAND, setback=setback)
                graph = topology_request(dict(input={**case, "site": site}, select="central", use_gcn=False),
                                         False, lambda _: None)
                request = dict(site_redline=LAND, building_setback=setback, topology=graph,
                               confirmed_topology=graph["checksum"], compare_schemes=True)
                vocab = read_vocabulary()
                state = generation_input(request, case["brief"], vocab)
                report = generation_report(request, build_graph(vocab, None, approved=True).invoke(state))
                self.assertEqual(report["status"], "completed")
                self.assertEqual(report["boundary"]["placement"]["setback_verified"], bool(setback))
                for scheme in report["schemes"]:
                    layout = scheme["layout"]
                    polygons = [Polygon(p["exterior"], p["holes"]) for p in layout["footprint"]["polygons"]]
                    self.assertTrue(Polygon(setback or LAND).buffer(1e-7).covers(unary_union(polygons)))
                    built = unary_union([Polygon(r) for r in [*layout["rooms"].values(), layout["corridor"]]])
                    self.assertLess(unary_union(polygons).symmetric_difference(built).area, 1e-6)
                    self.assertLess(layout["footprint"]["area_m2"], Polygon(setback or LAND).area)
                with self.assertRaisesRegex(DesignError, "场地边界已更改"):
                    changed = {"site_redline": None} if setback else {"building_setback": SETBACK}
                    generation_input(request | changed, case["brief"], vocab)
