"""Orthogonal axes, measured cuts and actual post routes only. Coordinates in metres."""
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from shapely import LineString, box, union_all

N = 2
INK = "#1E3541"
MUTED = "#4A6373"
GREEN = "#007359"
BLUE = "#1755B0"
STAFF = "#9EDBC6"
LOCAL = "#D8EEE5"
ENDPOINT = "#E5E2F1"
PUBLIC = "#D6EAF7"
WAIT = "#FFDD99"
GREY = "#F6F7F6"
GAP = "#F8A58F"
WINDOW = "#8B3895"
YARD = "#EBF1D0"


@lru_cache(None)
def _font(size, bold):
    path = "C:/Windows/Fonts/msyh" + ("bd" if bold else "") + ".ttc"
    return ImageFont.truetype(path, N * size)


def _text(d, x, y, text, size, fill=INK, bold=False, anchor="mm", halo=0):
    d.text((round(N*x), round(N*y)), text, font=_font(size, bold), fill=fill, anchor=anchor,
           stroke_width=N * halo, stroke_fill="white")


def _styles(p, g, result):
    staff = result["summary"]["staff_nodes"]
    graph = g["nodes"]
    table = {}
    rooms = p["rooms"]
    roles = defaultdict(set)
    hosts = {}
    for e in g["relations"]:
        if e["type"] not in {"door", "open", "interface"}:
            continue
        for k in ("a", "b"):
            roles[e[k]].update(e["roles"])
        if e["type"] == "interface":
            key = e["b"][1:]
            hosts[e["a"]] = e.get("entrance_role", "patient" if key == "main" else key)
    clinical = result["paths"]["clinical"]
    offices = {e["a"] for e in g["relations"] if "clinical_route" in e}
    primary = p.get("source_contract", {}).get("primary", "main")
    lobby = next((e["a"] for e in g["relations"] if e["b"] == "@" + primary), None)
    for k, node in graph.items():
        kind = node["kind"]
        if k in result.get("projected_terminals", {}):
            table[k] = (ENDPOINT, result["projected_terminals"][k] + "端", False)
        elif k in staff:
            table[k] = (STAFF, "医护" + str(staff.index(k)+1), True)
        elif kind == "waiting":
            table[k] = (WAIT, rooms[k]["name"], True)
        elif k in rooms:
            name = rooms[k]["name"]
            if k in clinical:
                name = "诊" + name.rsplit("诊室", 1)[-1] if "诊室" in name else name
                if name == "诊":
                    name = "诊室"
            elif name.startswith(rooms[k]["service"]):
                name = name[len(rooms[k]["service"]):] or name
            table[k] = (LOCAL if k in offices else GREY, name, k in offices)
        elif k == lobby:
            table[k] = (PUBLIC, "门厅", True)
        elif hosts.get(k) in ("logistics", "waste"):
            table[k] = ("#ECEBE5", "补给" if hosts[k] == "logistics" else "污物", False)
        else:
            public = "patient" in roles[k]
            label = "分流" if node["group"] == "public" and public else ""
            table[k] = (PUBLIC if public else LOCAL, label, False)
    return table


def _routes(paths):
    """One office and waiting pair per service, preserving shared final segments."""
    shown = set()
    for _, rec in sorted(paths["clinical"].items()):
        witness = rec["witness"]
        if not witness or witness["staff"][0] in shown:
            continue
        if any("indoor_m" not in rec[who] for who in ("patient", "staff")):
            continue
        shown.add(witness["staff"][0])
        for who, color in (("patient", BLUE), ("staff", GREEN)):
            yield color, rec[who]["onward"]["polyline"]


def _room_label(d, corners, title, bold, routes):
    if not title:
        return
    (l, t), (r, b) = corners
    w, h = (r - l) / N, (b - t) / N
    lines = [title]
    if len(title) > 2 and w < 17 * len(title) and h > 57:
        mid = (len(title) + 1) // 2
        lines = [title[:mid], title[mid:]]
    size = min(24 if bold else 19, int((h - 9) / (1.25 * len(lines))))
    while size > 10 and max(_font(size, bold).getlength(s) for s in lines) > (w - 9) * N:
        size -= 1
    if size < 11:
        return
    choices = []
    for n in range(size, min(size, 14)-1, -1):
        fw = max(_font(n, bold).getlength(s) for s in lines) / N
        fh = len(lines) * n * 1.2
        for i, j in [(0, 0), (0, -1), (0, 1), (-1, 0), (1, 0), (1, -1), (-1, 1)]:
            x = (l + r) / (2*N) + i * max(0, (w - fw)/2 - 6)
            y = (t + b) / (2*N) + j * max(0, (h - fh)/2 - 6)
            collision = routes.intersection(box(x-fw/2-6, y-fh/2-4, x+fw/2+6, y+fh/2+4)).length
            choices.append((collision + abs(i) + abs(j) + (size-n)*.3, x, y, n))
        if min(choices)[0] <= 1:
            break
    score, x, y, size = min(choices)
    for j, value in enumerate(lines):
        _text(d, x, y + (j - (len(lines)-1)/2) * size * 1.2, value, size, INK, bold, halo=int(score > 3))


def render(p, g, result, output_path):
    plan = result["plan"]
    summary = result["summary"]
    cells = plan["boxes"]
    styles = _styles(p, g, result)
    footprint = union_all([box(*v) for v in cells.values()])
    x0, y0, x1, y1 = footprint.bounds
    scale = min(44, 2040 / (x1-x0), 1520 / (y1-y0))
    w = int(max(1460, 320 + (x1-x0) * scale))
    h = int(365 + (y1-y0) * scale)
    paper = Image.new("RGB", (N*w, N*h), "white")
    d = ImageDraw.Draw(paper)

    def point(x, y):
        return (round(N * (w/2 + scale*(x - (x0+x1)/2))), round(N * (176 + scale*(y1-y))))

    def corners(r):
        return [point(r[0], r[3]), point(r[2], r[1])]

    def line(a, b, width, color):
        d.line([(round(N*x), round(N*y)) for x, y in [a, b]], fill=color, width=round(width*N))

    kind = "局部试排" if summary["missing"] else "整层复核"
    _text(d, 54, 53, f"医护干路   /   {kind}", 32, INK, True, "lm")
    note = f'{summary["rooms"]} / {summary["task"]} 房      {summary["entries"]} 入口'
    note += f'      {summary["verified"]} / {summary["openings"]} 开口'
    if summary["columns"]:
        label = "诊断排柱" if summary.get("diagnostic_grid") else "柱网"
        note += f'      {label} {summary["columns"]} 柱'
    else:
        note += "      柱网未决"
    _text(d, w-54, 53, note, 21, MUTED, False, "rm")
    line((54, 98), (w-54, 98), 1, "#C8D4D9")

    env = result["assembled"]["enclosure"]
    for gap in env["voids"]:
        d.polygon([point(*q) for q in gap["outline"]], fill=GAP)
        for hole in gap["holes"]:
            d.polygon([point(*q) for q in hole], fill="white")
    for yard in plan.get("courts", []):
        d.polygon([point(*q) for q in yard["outline"]], fill=YARD)
    for key, r in cells.items():
        d.rectangle(corners(r), fill=styles[key][0])
    wall = max(2, round(N * scale * .18))
    for r in cells.values():
        a, b = corners(r)
        d.line([a, (a[0], b[1]), b, (b[0], a[1]), a], fill=INK, width=wall)
    for edge in getattr(footprint.boundary, "geoms", [footprint.boundary]):
        d.line([point(*q) for q in edge.coords], fill=INK, width=round(wall*1.45))
    # Mark a thin unassigned slit even if the two exterior wall lines nearly meet.
    for gap in env["voids"]:
        l, b, r, t = gap["bounds"]
        if min(r-l, t-b) * scale * N < 2.2*wall:
            c = point((l+r)/2, (b+t)/2)
            d.ellipse((c[0]-5*N, c[1]-5*N, c[0]+5*N, c[1]+5*N), fill=GAP, outline="white", width=N)

    verified = set(result["review"]["verified"])
    for cut in plan["doors"]:
        x, y = cut["point"]
        j, v = cut["axis"], cut["width"]/2
        pts = [point(x + t*j, y + t*(1-j)) for t in (-v, v)]
        d.line(pts, fill="white", width=round(wall*1.7 + N))
        if cut["id"] not in verified:
            d.line(pts, fill="#B43E2F", width=wall)
        elif cut["kind"] == "window":
            d.line(pts, fill=WINDOW, width=wall)
        elif cut["kind"] == "door":
            d.line(pts, fill="#8D9AA1", width=N)

    routes = list(_routes(result["paths"]))
    lines = []
    for color, path in routes:
        pts = [point(*q) for q in path]
        lines.append(LineString([(x/N, y/N) for x, y in pts]))
        d.line(pts, width=N*7, fill="white", joint="curve")
    for color, path in routes:
        pts = [point(*q) for q in path]
        d.line(pts, width=N*(5 if color == BLUE else 3), fill=color, joint="curve")
        for x, y in [pts[0], pts[-1]]:
            d.ellipse((x-5*N, y-5*N, x+5*N, y+5*N), fill=color, outline="white", width=N)
    blocked = union_all(lines)
    for k, r in cells.items():
        _room_label(d, corners(r), *styles[k][1:], blocked)
    for x, y in plan.get("columns", []):
        d.rectangle(corners((x-.18, y-.18, x+.18, y+.18)), fill=INK)

    entry_names = {"main": "主入口", "side": "次入口", "staff": "医护", "logistics": "补给",
                   "in": "补给", "out": "污物", "waste": "污物"}
    captions = []
    held = []
    for cut in plan["doors"]:
        if cut["kind"] != "interface":
            continue
        r, j = cells[cut["a"]], cut["axis"]
        sign = -1 if cut["point"][j] == r[j] else 1
        dx, dy = sign*(1-j), -sign*j
        x, y = [a/N for a in point(*cut["point"])]
        pts = [(x + dx*4, y + dy*4), (x + dx*18 + dy*8, y + dy*18 - dx*8),
               (x + dx*18 - dy*8, y + dy*18 + dx*8)]
        color = GREEN if cut["anchor"] == "staff" else INK
        d.polygon([(round(u*N), round(v*N)) for u, v in pts], fill=color)
        label = entry_names.get(cut["anchor"], cut["anchor"])
        held.append(box(x+dx*11-9, y+dy*11-9, x+dx*11+9, y+dy*11+9))
        captions.append((x, y, dx, dy, label, color))
    occupied = [box(a/N, b/N, c/N, f/N) for (a, b), (c, f) in map(corners, cells.values())]
    for x, y, dx, dy, label, color in captions:
        width = _font(18, True).getlength(label)/N
        for shift in range(0, 106, 7):
            a = x + dx*(26 + width/2 + shift)
            b = y + dy*(36 + shift)
            text_box = box(a-width/2-3, b-12, a+width/2+3, b+12)
            if all(text_box.disjoint(zone) for zone in held+occupied):
                break
        held.append(text_box)
        _text(d, x + dx*(26 + shift), b, label, 18, color, True, "lm" if dx > 0 else "rm" if dx < 0 else "mm", 1)

    line((54, h-107), (w-54, h-107), 1, "#C8D4D9")
    legend = [(STAFF, "医护干路"), (PUBLIC, "公共通行"), (WAIT, "候诊")]
    if result.get("projected_terminals"):
        legend.append((ENDPOINT, "工作端（组团未落）"))
    if routes:
        legend.extend([(GREEN, "医办至诊室"), (BLUE, "候诊至诊室")])
    if any(q["kind"] == "window" for q in plan["doors"]):
        legend.append((WINDOW, "服务窗"))
    if plan["courts"]:
        legend.append((YARD, "庭院"))
    if env["unassigned_m2"]:
        legend.append((GAP, f'未分配 {env["unassigned_m2"]:.2f} m²'))
    x, y = 54, h - 55
    for color, text in legend:
        d.rectangle(((x*N, (y-8)*N), ((x+16)*N, (y+8)*N)), fill=color)
        _text(d, x+26, y, text, 18, MUTED, False, "lm")
        x += 54 + int(_font(18, False).getlength(text) / N)
    size = 5 if scale > 24 else 10
    a = w - 54 - scale*size
    line((a, y), (w-54, y), 3, INK)
    for value in (0, size):
        q = a + scale*value
        line((q, y-7), (q, y+7), 2, INK)
        _text(d, q, y+23, f"{value} m" if value else "0", 15)
    output = Path(output_path)
    image = BytesIO()
    paper.resize((w, h), Image.Resampling.LANCZOS).save(image, format="PNG")
    if output.exists():
        if output.read_bytes() != image.getvalue():
            raise FileExistsError("Different drawing already present: " + str(output))
    else:
        with output.open("xb") as f:
            f.write(image.getvalue())
    return output
