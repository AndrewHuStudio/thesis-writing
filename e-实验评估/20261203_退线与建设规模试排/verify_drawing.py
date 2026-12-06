"""Verify the reopened Rhino curves against the agreed program and draw the plan key."""
from itertools import combinations
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union


HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def verify():
    program = read("空间清单.json")
    source = read("场地与规模.json")
    result = read("平面生成报告.json")
    saved = read("Rhino回读.json")
    objects = saved["objects"]
    assert saved["units"] == "Meters"
    setback, = [Polygon(o["points"]) for o in objects if o["layer"] == "setback"]
    corridor, = [Polygon(o["points"]) for o in objects if o["layer"] == "corridor"]
    assert setback.equals_exact(Polygon(source["building_setback"]), 1e-7)
    rows = [o for o in objects if o["layer"] == "room"]
    rooms = {o["room_id"]: Polygon(o["points"]) for o in rows}
    assert len(rooms) == len(rows) == len(program["rooms"])
    assert set(rooms) == {r["id"] for r in program["rooms"]}
    assert result["program"]["rooms"] == program["rooms"]
    shapes = [*rooms.values(), corridor]
    assert all(p.is_valid for p in shapes)
    overlap = sum(a.intersection(b).area for a, b in combinations(shapes, 2))
    occupied = unary_union(shapes)
    outside = occupied.difference(setback).area
    assert overlap < 1e-6 and outside < 1e-6
    doors = [LineString(o["points"]) for o in objects if o["layer"] == "door"]
    assert len(doors) == len(rooms)
    measured = {}
    for r in program["rooms"]:
        shape = rooms[r["id"]]
        assert r["min_area_m2"] - 1e-6 <= shape.area <= r["max_area_m2"] + 1e-6
        door, = [d for d in doors if shape.boundary.buffer(1e-6).covers(d)]
        assert corridor.boundary.buffer(1e-6).covers(door)
        assert abs(door.length - program["door_width_m"]) < 1e-6
        measured[r["id"]] = dict(name=r["name"], net_m2=round(shape.area, 2), corridor_door_m=round(door.length, 2))
    gross = program["floor_budget"]["gross_m2"]
    reserve = program["floor_budget"]["wall_reserve_m2"]
    assert occupied.area + reserve <= gross + 1e-6
    data = dict(rhino=saved["rhino"], units="metres", setback_m2=round(setback.area, 2),
                room_net_m2=round(sum(p.area for p in rooms.values()), 2), corridor_m2=round(corridor.area, 2),
                occupied_m2=round(occupied.area, 2), gross_budget_m2=gross, remaining_m2=round(gross - occupied.area, 2),
                overlap_m2=round(overlap, 6), outside_m2=round(outside, 6), room_measurements=measured,
                entry=result["layout"]["entry"], required_room_to_room=program["required_connections"])
    (HERE / "面积与门洞核验.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    draw(setback, corridor, rooms, doors, data)
    print(data["room_net_m2"], data["corridor_m2"], data["occupied_m2"], data["remaining_m2"])


def draw(setback, corridor, rooms, doors, data):
    canvas = Image.new("RGB", (1500, 1030), "white")
    pen = ImageDraw.Draw(canvas)
    fontpath = Path("C:/Windows/Fonts/msyh.ttc")
    def label(x, y, value, size=23, color="#20323c", anchor="la"):
        pen.text((x, y), value, fill=color, font=ImageFont.truetype(str(fontpath), size), anchor=anchor)
    xmin, ymin, xmax, ymax = setback.bounds
    scale = min(890 / (xmax - xmin), 790 / (ymax - ymin))
    def xy(point):
        return (70 + (point[0] - xmin) * scale, 920 - (point[1] - ymin) * scale)
    def ring(poly):
        return [xy(pt) for pt in poly.exterior.coords]
    label(62, 40, "普通门诊首层草案", 42)
    label(65, 108, "蓝线为建筑退线   ·   按 Rhino 文件回读曲线绘制", 22)
    pen.line(ring(setback), fill="#315fc6", width=4)
    pen.polygon(ring(corridor), fill="#cee4eb", outline="#4d7b89", width=2)
    label(1010, 157, "编号    空间                       净面积", 23)
    for i, (rid, row) in enumerate(data["room_measurements"].items(), 1):
        shape = rooms[rid]
        pen.polygon(ring(shape), fill="#ece9dc", outline="#474e4c", width=2)
        cx, cy = xy(shape.centroid.coords[0])
        label(cx, cy, str(i), 25, anchor="mm")
        y = 220 + 43 * (i - 1)
        label(1015, y, str(i), 22)
        label(1080, y, row["name"], 22)
        label(1425, y, f"{row['net_m2']:g} m²", 22, anchor="ra")
    for door in doors:
        pen.line([xy(p) for p in door.coords], fill="#ca581d", width=6)
    x, y = xy(data["entry"])
    pen.polygon([(x, y + 2), (x - 8, y + 18), (x + 8, y + 18)], fill="#20323c")
    label(x, y + 22, "入口", 20, anchor="ma")
    label(1010, 745, f"房间净面积   {data['room_net_m2']:g} m²", 25)
    label(1010, 794, f"走廊             {data['corridor_m2']:g} m²", 25)
    label(1010, 843, f"预算余量      {data['remaining_m2']:g} m²", 25)
    label(1010, 930, "橙线为门洞，每处 1.20 m", 20)
    pen.line([(70, 975), (70 + 5 * scale, 975)], fill="#20323c", width=3)
    label(70, 980, "0", 17)
    label(70 + 5 * scale, 980, "5 m", 17, anchor="ra")
    canvas.save(HERE / "首层平面预览.png")


if __name__ == "__main__":
    verify()
