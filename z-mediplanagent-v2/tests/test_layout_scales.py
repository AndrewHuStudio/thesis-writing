"""Control the room count, the indoor area fraction and the site's aspect ratio separately."""
from math import sqrt
import unittest

from agents.layout.layout_engine.study import explore
from services.geometry.verification import verify
from services.documents.spatial_program import derive, group_interfaces
from test_layout_regions import problem_for, rect


def commission(count, load, aspect):
    data = problem_for("模拟设计委托，保留一处康复景观。", count=count, minimum=9, maximum=9)
    width = round(sqrt(9*count*aspect/load), 3)
    depth = round(sqrt(9*count/(aspect*load)), 3)
    site = data["site"]
    site.update(redline=rect(0, 0, width+4, depth+4), buildable=rect(2, 2, width+2, depth+2))
    site["entrances"][0]["point"] = [round(width/2+2, 3), 0]
    brief = data["brief"]
    for i, row in enumerate(brief["rooms"]):
        row.update(group="测试" + str(i//4))
    brief["audit"]["spatial_program"] = derive(brief["audit"]["requirements"], brief["basis"], brief["rooms"])
    topology = data["topology"]
    topology["group_interfaces"] = group_interfaces(brief, topology)
    return data


class ScaleMatrix(unittest.TestCase):
    def test_site_change_preserves_program_group_interfaces_and_service_route(self):
        for n in (6, 12, 24, 48):
            base = commission(n, .50, 1)
            for load, aspect in ((.50, 1), (.70, 1), (.50, 2)):
                with self.subTest(count=n, load=load, aspect=aspect):
                    data = commission(n, load, aspect)
                    self.assertEqual(data["brief"], base["brief"])
                    self.assertEqual(data["topology"], base["topology"])
                    result = explore(**data, method="auto")
                    m = result["measurements"]
                    if n == 6 and load == .70:
                        self.assertEqual(result["conflicts"][0]["code"], "square_capacity")
                        self.assertFalse(result["candidates"])
                        continue
                    c, = result["candidates"]
                    self.assertEqual(verify(**data, candidate=c), c["receipt"])
                    self.assertEqual(m["journey_paths"]["visit"], [str(i) for i in range(n)])
                    self.assertEqual(m["partition"]["indoor_union_m2"], 9*n)
                    self.assertEqual(m["partition"]["outdoor"][0]["kind"], "landscape")
                    self.assertEqual(len(m["group_interfaces"]), (n-1)//4)
                    self.assertEqual(len(c["geometry"]["entrances"]), 1)
