"""Synthetic commissions in metres. Edges follow the counterclockwise redline."""

from shapely import LineString, Polygon
from layout_engine.site import domain


def site(name, size, points, retreats, roads, gates, outdoor, demand):
    # Intersect adjoining inward offset lines, retaining concave vertices.
    edges = [LineString([point, points[(i + 1) % len(points)]]) for i, point in enumerate(points)]
    assert len(edges) == len(retreats) and Polygon(points).exterior.is_ccw
    offsets = []
    for edge, d in zip(edges, retreats):
        a, b = edge.offset_curve(d).coords
        offsets.append(LineString([[2 * x - y for x, y in zip(a, b)], [2 * y - x for x, y in zip(a, b)]]))
    inner = [list(offsets[i - 1].intersection(e).coords[0]) for i, e in enumerate(offsets)]
    ends = []
    for role, (i, f, title) in gates.items():
        e = edges[i]
        a = e.interpolate(f, normalized=True)
        tie = e.offset_curve(-roads[i][1] / 2).interpolate(f, normalized=True)
        ends.append(
            dict(id=role, point=list(a.coords[0]), road_point=list(tie.coords[0]), edge=i, label=title)
        )

    def shape(coords):
        return {"polygon": {"exterior": [*coords, coords[0]], "holes": []}}

    layout_site = dict(
        units="m",
        boundary=shape(points),
        buildable_areas=[shape(inner)],
        setbacks=retreats,
        roads=[dict(edge=i, name=n, width=w) for i, (n, w) in roads.items()],
        entrance_anchors=ends,
        reservations=outdoor,
    )
    p = dict(
        campus=True,
        whole_design=True,
        spatial=True,
        commission=name,
        gross=size,
        layout_site=layout_site,
        demand=demand,
    )
    domain(p)
    return p


def commissions():
    return {
        "L": site(
            "大型综合医院",
            [15000, 25000],
            [
                [24, 0],
                [263, 0],
                [300, 27],
                [300, 202],
                [272, 240],
                [186, 240],
                [186, 213],
                [136, 213],
                [136, 240],
                [0, 240],
                [0, 24],
            ],
            [28, 17, 19, 13, 13, 9, 10, 9, 13, 21, 18],
            {
                0: ("城市主干道", 40),
                2: ("住院探访路", 24),
                4: ("物流支路", 14),
                8: ("院区服务路", 16),
                9: ("急救次干道", 26),
            },
            {
                "main": (0, 0.53, "门诊公众"),
                "emergency": (9, 0.67, "急救及急诊"),
                "inpatient": (2, 0.60, "住院探访"),
                "staff": (8, 0.70, "医护"),
                "logistics": (4, 0.30, "清洁物资"),
                "waste": (8, 0.18, "污物外运"),
            },
            ["南侧入口前场、落客与步行集散", "西侧急救前场", "北部凹口保留绿地及后勤转运", "东侧住院落客"],
            "综合门诊及多专科、急诊抢救、留观输液、共享医技、住院首层和竖向联系、独立后勤。病房在楼上。",
        ),
        "M": site(
            "中型综合门诊",
            [3000, 5000],
            [[0, 9], [12, 0], [110, 0], [98, 73], [78, 85], [0, 85]],
            [6, 6, 6, 5, 5, 11],
            {5: ("城市次干道", 24), 1: ("后勤支路", 12), 4: ("公交接驳路", 16)},
            {
                "main": (5, 0.50, "门诊公众"),
                "staff": (4, 0.40, "医护"),
                "logistics": (1, 0.48, "清洁补给"),
                "waste": (1, 0.79, "污物外运"),
            },
            ["西侧公交步行广场", "南侧卸货场", "削角绿地"],
            "多科室共享医技与治疗资源，药事、医护工作、公共服务、后勤。",
        ),
        "S": site(
            "社区医疗中心",
            [600, 900],
            [[0, 0], [48, 0], [48, 27], [39, 36], [6, 36], [0, 22]],
            [3, 4, 4, 5, 3, 3],
            {3: ("社区步行街", 10), 1: ("街坊支路", 8), 5: ("服务巷", 6)},
            {
                "main": (3, 0.5, "社区公众"),
                "staff": (1, 0.81, "医护"),
                "logistics": (1, 0.22, "物资"),
                "waste": (5, 0.55, "污物转运"),
            },
            ["北侧社区步行前场", "东北街角退让", "东西分设补给与回收"],
            "单层全科、慢病随访、公共卫生、基础检查和处置、药事与保障。可复合使用。",
        ),
    }
