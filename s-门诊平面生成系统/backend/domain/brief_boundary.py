"""Read explicitly dimensioned design boundaries from task-brief text, in metres."""

import math
import re
import unicodedata

from domain.inputs import DesignError, boundary_from


NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
POINT = rf"\(\s*({NUMBER})\s*,\s*({NUMBER})\s*\)"
SCOPE = r"建筑(?:外轮廓|外边界|边界)|单元(?:外轮廓|外边界|边界)|设计边界|可布置范围|建筑平面|设计范围"
UNIT = r"毫米|厘米|米|mm|cm|m"
METRES = {"毫米": .001, "mm": .001, "厘米": .01, "cm": .01, "米": 1, "m": 1}
DIRECTION = re.compile(rf"(东西|南北)(?:向|方向)?\s*(?:长|宽|尺寸)?\s*(?:约?为)?\s*({NUMBER})\s*({UNIT})(?![a-z2²])")
RECT_SCOPE = re.compile(rf"({SCOPE})\s*(?:是|为一个|为一|为|呈|:)?\s*(?:矩形[,，、: ]*)?(?=东西|南北)")
VERTICES = re.compile(rf"({SCOPE})\s*(?:的)?(?:顶点|折点)(?:坐标)?\s*\(\s*({UNIT})\s*\)\s*[:为]\s*(.+)")
AREA = re.compile(rf"(?:总|边界)?面积\s*(?:约?为)?\s*({NUMBER})\s*(?:平方米|m2|㎡)")
SIDES = "南东北西"  # order of the generated rectangular ring


def rectangle_points(statement, text):
    measurements = DIRECTION.findall(statement)
    dims = {axis: float(size) * METRES[unit] for axis, size, unit in measurements}
    if len(dims) != 2 or min(dims.values()) <= 0 or len(measurements) != 2:
        raise DesignError("需要矩形东西向与南北向的确定尺寸及单位。")
    if "约" in statement or re.search(r"扣除|切角|凹口|缺口|非矩形|近似|旋转", statement):
        raise DesignError("请核对矩形尺寸及轮廓变化，或提供按顺序排列的顶点。")
    frame_parts = re.split(r"[。,、\n;；]", text)
    origins = [s for s in frame_parts if "原点" in s]
    axes = [s for s in frame_parts if re.search(r"[XY]轴", s, re.I)]
    if (any(not re.fullmatch(r"以西南角为(?:坐标)?原点", s) for s in origins) or
            any(not re.fullmatch(r"向东为X轴正向|向北为Y轴正向|X轴正向向东|Y轴正向向北", s, re.I) for s in axes)):
        raise DesignError("请核对坐标原点和轴方向，或直接提供轮廓顶点。")
    width, height = dims["东西"], dims["南北"]
    return [[0., 0.], [width, 0.], [width, height], [0., height], [0., 0.]]


def polygon_points(match):
    coords = match[3]
    # Only ordered, explicit pairs with known separators can become a ring.
    if not re.fullmatch(rf"{POINT}(?:\s*(?:、|,|→|->|\s)\s*{POINT}){{2,100}}\s*", coords):
        raise DesignError("顶点列表中含有未识别的坐标或说明，请核对边界。")
    scale = METRES[match[2]]
    ring = [[float(x) * scale, float(y) * scale] for x, y in re.findall(POINT, coords)]
    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def read_entry(clauses, result, rectangular, coordinate_scale):
    declarations = [s.strip() for clause in clauses for s in re.split(r",\s*(?=(?:单元|主要|主)?入口)", clause)
                    if re.match(r"(?:单元|主要|主)?入口(?:中心|位置|设在|设于|位于|固定在|在)", s)]
    if not declarations:
        return
    if len(declarations) > 1:
        raise DesignError("存在多项入口定位要求，请确认采用哪个入口。")
    entry = declarations[0].split(",其他")[0]
    result["evidence"].append(entry)
    side = re.search(r"([东南西北])(?:侧|边)", entry)
    ring = result["boundary"]
    edge = SIDES.index(side[1]) if rectangular and side else None
    points = re.findall(POINT, entry)
    if len(points) > 1:
        raise DesignError("入口中心坐标不唯一。")
    if points:
        unit = re.search(rf"\)\s*({UNIT})(?![a-z])", entry)
        scale = METRES[unit[1]] if unit else coordinate_scale
        if scale is None:
            raise DesignError("轮廓使用了多种长度单位，请注明入口坐标单位。")
        point = [float(v) * scale for v in points[0]]
    elif edge is not None and "中点" in entry:
        point = [(a + b) / 2 for a, b in zip(ring[edge], ring[edge + 1])]
    else:
        raise DesignError("入口位置需要明确坐标或矩形某边的中点。")
    if edge is None:
        edges = [i for i, (a, b) in enumerate(zip(ring, ring[1:]))
                 if math.isclose(math.dist(a, point) + math.dist(point, b), math.dist(a, b),
                                 rel_tol=0, abs_tol=1e-9)]
        if len(edges) != 1:
            raise DesignError("入口中心应位于一条确定的边界边上。")
        edge = edges[0]
    midpoint = [(a + b) / 2 for a, b in zip(ring[edge], ring[edge + 1])]
    if "中点" in entry and math.dist(point, midpoint) > 1e-7:
        raise DesignError("入口中点与任务书给定的坐标冲突。")
    result.update(entrance_edge=edge, entrance_point=point)


def extract_design_boundary(brief):
    text = unicodedata.normalize("NFKC", brief)
    clauses = [part.strip() for part in re.split(r"[。\n;；]", text) if part.strip()]
    candidates = [s for s in clauses if VERTICES.search(s) or
                  (RECT_SCOPE.search(s) and "矩形" in s and DIRECTION.search(s))]
    if len(candidates) != 1:
        return {"status": "unresolved", "reason": "有多处边界描述，请选择设计范围。" if candidates else
                "缺少可直接还原的轮廓。可提供东西与南北尺寸的矩形，或提供带单位的有序顶点。"}
    statement = candidates[0]
    try:
        if "场地红线" in statement or "用地红线" in statement:
            raise DesignError("请区分用地红线与本次需要配置空间的设计边界。")
        match = VERTICES.search(statement)
        ring = polygon_points(match) if match else rectangle_points(statement, re.sub(r"[ \t]+", "", text))
        scope = (match or RECT_SCOPE.search(statement))[1]
        if scope == "可布置范围" and re.search(r"(?:门诊|诊疗)单元", text):
            scope = "门诊单元可布置范围"
        result = {"status": "ready", "scope": scope, "units": "m",
                  "boundary": ring, "evidence": [statement],
                  "coordinate_frame": "任务书顶点坐标" if match else "局部坐标，西南角为原点，东为 X 正向、北为 Y 正向"}
        scales = {METRES[match[2]]} if match else {METRES[unit] for _, _, unit in DIRECTION.findall(statement)}
        if not match:
            result["evidence"].extend(s for s in clauses if "原点" in s and s != statement)
        read_entry(clauses, result, match is None, next(iter(scales)) if len(scales) == 1 else None)
        frame = boundary_from(result)
        area = frame["summary"]["area_m2"]
        if any(not math.isclose(float(value), area, abs_tol=.01) for value in AREA.findall(statement)):
            raise DesignError("任务书标注面积与轮廓计算面积不一致。")
        result["area_m2"] = area
        if area < .01:
            raise DesignError("设计边界面积过小，请核对单位。")
        return result
    except (DesignError, OverflowError) as error:
        return {"status": "unresolved", "reason": str(error), "evidence": [statement]}
