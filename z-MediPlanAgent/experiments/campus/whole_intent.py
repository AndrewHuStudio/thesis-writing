"""Human experimental intent for frozen M. Contains no prior generation geometry."""

from .traffic_cases import node, graph, PUBLIC, STAFF

WASTE = ["staff", "waste"]
SUPPLY = ["staff", "logistics"]
BACK = ["staff", "logistics", "waste"]


def commission(p, alternative=False):
    # Each group has a front interface and optionally a work interface.
    nodes = {}
    sizes = {}
    edges = []

    def add(k, label, group, area, cap, short, aspect):
        nodes[k] = node(label, group, "traffic")
        sizes[k] = dict(area=area, cap=cap, short=short, aspect=aspect)

    def link(a, b, roles=PUBLIC, typ="door", **attrs):
        edges.append((typ, a, b, roles, attrs))

    def rooms(group, keys):
        for k in keys.split():
            nodes[k] = node(p["rooms"][k]["name"], group)
            sizes[k] = p["rooms"][k].copy()

    def waiting(k):
        nodes[k].update(kind="waiting", transit=True)

    def serve(a, keys):
        for k in keys.split():
            link(a, k, ["patient"], "serves")

    def attach(a, keys, roles=PUBLIC):
        for k in keys.split():
            link(a, k, roles)

    add("hall", "门诊大厅", "public", p["brief"]["lobby"], 340, 7, 5)
    add("clinic", "专科分配", "public", 95, 235, 3.8, 15)
    add("diagnostics", "检查与回诊", "public", 98, 240, 4, 15)
    add("treatment", "治疗候药分配", "public", 70, 235, 3.6, 16)
    add("support", "专用后勤联系", "back", 76, 210, 2.8, 22)
    link("hall", "clinic", PUBLIC, "open", width=3)
    link("hall" if not alternative else "clinic", "diagnostics", PUBLIC, "open", width=3)
    link("diagnostics" if not alternative else "hall", "treatment", PUBLIC, "open", width=3)
    link("hall", "@main", PUBLIC, "interface", face="W", width=3, source="brief")
    link("support", "@logistics", SUPPLY, "interface", face="S", width=1.6, source="brief")
    link("support", "@waste", WASTE, "interface", face="S", width=1.6, source="brief")
    # Two independent registration points, each open to the appointed distribution space.
    for n, keys, h, desk in [
        ("intake", "A01 A03 A05 A07 A09 A10 A11", "hall", "A03"),
        ("return", "A02 A04 A06 A08", "clinic", "A04"),
    ]:
        rooms(n, keys)
        add(n, "门诊服务区", n, 26, 74, 2.6, 8)
        for k in keys.split():
            if k == desk:
                link(n, k, ["patient"], "window")
                link(n, k, STAFF)
            else:
                link(n, k)
        link(h, n, PUBLIC, "open")
    for t in ["no_door", "no_wall", "different_group", "different_path"]:
        link("A01", "A02", ["patient"], t, source="brief", basis="分诊分设，服务初诊与预约")
    for unit, h, keys, work in [
        ("B", "clinic", "B02 B03 B04 B05 B06 B07", "B08"),
        ("C", "clinic", "C02 C03 C04 C05 C06 C07", "C08"),
        ("D", "diagnostics", "D02 D03 D04 D05 D06 D07", "D08"),
        ("E", "clinic", "E02 E03 E04 E05", "E06"),
    ]:
        wait = unit + "01"
        rooms(unit, wait + " " + keys + " " + work)
        waiting(wait)
        nodes[wait]["distribution"] = True
        attach(wait, keys)
        serve(wait, keys)
        link(wait, work, STAFF)
        link(work, keys.split()[-1], STAFF)
        link(h, wait, PUBLIC, "open")
    rooms("G", "G01 G02 G03 G04 G05 G06 G07 G08 G09")
    waiting("G01")
    add("imaging", "影像医护通道", "G", 28, 67, 2.4, 9)
    attach("G01", "G02 G04 G06 G07 G08")
    serve("G01", "G02 G04 G06 G07 G08")
    attach("imaging", "G03 G05 G09", STAFF)
    link("G02", "G03", STAFF)
    link("G04", "G05", STAFF)
    link("diagnostics", "G01", PUBLIC, "open")
    link("diagnostics", "imaging", STAFF)
    rooms("H", "H01 H02 H03 H04 H05 H06 H07")
    waiting("H01")
    add("lab", "检验工作通道", "H", 25, 64, 2.4, 9)
    attach("H01", "H02 H03")
    serve("H01", "H02 H03")
    attach("lab", "H04 H05 H06 H07", STAFF)
    link("lab", "H02", WASTE)
    link("lab", "H03", STAFF)
    link("diagnostics", "H01", PUBLIC, "open")
    link("support", "lab", WASTE)
    rooms("J", "J01 J02 J03 J04 J05")
    waiting("J01")
    link("J01", "J02", ["patient"], "window", width=2.4)
    serve("J01", "J02")
    link("J01", "J05")
    link("J02", "J03", STAFF)
    link("J03", "J04", SUPPLY)
    link("treatment", "J01", PUBLIC, "open")
    link("support", "J04", SUPPLY)
    rooms("K", "K01 K02 K03 K04 K05 K06")
    add("care", "治疗分配", "K", 32, 70, 2.6, 9)
    attach("care", "K01 K02 K03 K05 K06")
    link("K05", "K04", STAFF)
    link("K05", "K01", STAFF)
    link("treatment", "care", PUBLIC, "open")
    link("support", "K02", WASTE)
    rooms("Z", "Z01 Z02 Z03 Z04 Z06")
    waiting("Z06")
    attach("Z06", "Z01 Z02 Z03 Z04")
    link("hall", "Z06", PUBLIC, "open")
    rooms("U", "U01 U02 U03 U04 Z05")
    add("team", "医护到达", "U", 28, 65, 2.6, 8)
    attach("team", "U01 U02 U03 U04 Z05", STAFF)
    link("clinic", "team", STAFF)
    link("team", "@staff", STAFF, "interface", face="N", source="brief")
    rooms("W", "W01 W02 W03")
    rooms("dirty", "W04 W05 W06 Z07")
    add("supply", "洁物分配", "W", 18, 54, 2.4, 9)
    attach("supply", "W01 W02 W03", SUPPLY)
    link("W01", "W02", SUPPLY)
    link("support", "supply", SUPPLY)
    attach("W05", "W04 W06 Z07", WASTE)
    link("support", "W05", WASTE)
    rooms("Y", "Y01 Y02 Y03")
    add("plant", "设备检修", "Y", 15, 48, 2.4, 8)
    attach("plant", "Y01 Y02 Y03", STAFF)
    link("support", "plant", STAFF)
    assert set(sizes) & p["rooms"].keys() == set(p["rooms"])
    g = graph("floor", nodes, edges, "research", "冻结任务书基础上的离线关系选择")
    return g, sizes
