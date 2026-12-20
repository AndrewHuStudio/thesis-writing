"""Draw review plates directly from the checked, versioned Phase 1 archive."""

from collections import Counter
from math import cos, sin, radians

from shapely.geometry import Polygon, shape

from experiments.phase1_evidence import OUT, read_archive
from experiments.reviewer.plates import Atlas, DIM, EDGE, FLOW, INK, PALE, RED, SEA, WHITE, ZONE, bound, mix

PDF = OUT.parents[1] / "MediPlan-Phase1.pdf"
ZONES = dict(Z01="门厅与候诊", Z02="门诊诊疗", Z03="医技检查", Z04="治疗处置",
             Z05="药房与收发", Z06="急诊", Z09="住院联系", Z11="医护办公", Z12="后勤保障",
             Z13="设备", Z14="交通及等候")
SITES = dict(A="单一入口锚点", B="双科室与双入口", C="狭长矩形", D="L 形边界",
             E="旋转 17° 的场地", F="内部禁建区", G="切角多边形", I="假设场地")
ROLES = ["patient", "staff", "logistics", "waste"]


def extent(view, pad=2):
    return bound([p for room in view["rooms"] for p in room["points"]], pad)


def dimensions(view):
    return "  /  ".join(f"{FLOW[k][0]} {v['count']}" for k, v in view["indoor"].items() if k in ROLES)


class Book(Atlas):
    def start(self, label, title, intro, source="首层  /  场地 XY  ·  米"):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.c.setLineCap(1)
        self.c.setLineJoin(1)
        key = str(self.page)
        self.c.bookmarkPage(key)
        self.c.addOutlineEntry(title, key)
        self.rect(42, 802, 22, 6, SEA)
        self.text(78, 801, "MEDIPLAN   /   01                         " + label, 12, SEA, True)
        self.text(1158, 801, source, 11, DIM, align="right")
        self.text(41, 748, title, 30, INK, True)
        self.text(43, 714, intro, 14, DIM, limit=1108)
        for y in (693, 51):
            self.line([(42, y), (1158, y)], EDGE)
        self.text(42, 25, "医院首层平面生成研究     /     真实模型联合验收     ·     概念试排，未作医疗工艺及规范合规判定", 11, DIM)
        self.text(1158, 24, f"{self.page:02d}", 14, SEA, True, "right")

    def labels(self, view, pt, panel, zone=False, detail=False):
        x, y, w, h = panel
        angle = (view["frame"]["basis"] or {}).get("ccw_deg", 0)
        for room in view["rooms"]:
            points = list(map(pt, room["points"]))
            centre = Polygon(points).centroid
            if not (x < centre.x < x + w and y < centre.y < y + h):
                continue
            if not all(x < u < x + w and y < v < y + h for u, v in points):
                continue
            c, s = cos(radians(angle)), sin(radians(angle))
            a, b, u, v = bound([(l*c + m*s, m*c - l*s) for l, m in points])
            width, height = u-a, v-b
            rot = height > width * 1.5
            if rot:
                width, height = height, width
            name = room["name"]
            size = min(14 if detail else 10, height * .62, (width-3)/len(name))
            if size < 5:
                for part in view["groups"]:
                    name = name.removeprefix(part) or name
                size = min(9, height * .64, (width-2)/len(name))
            if size < 4.25:
                continue
            self.c.saveState()
            self.c.translate(centre.x, centre.y)
            self.c.rotate(angle + (90 if rot else 0))
            if detail:
                self.rect(-len(name)*size*.51, -size*.56, len(name)*size*1.02, size*1.17, WHITE)
            self.text(0, -.35*size, name, size, "#0d292a" if zone else INK, False, "center")
            self.c.restoreState()

    def site(self, v, panel):
        pt = self.plan(v, panel, layer="zone", doors=False)
        for e in v["entries"]:
            if not e["proposed"] or e["id"] == "concept":
                p = pt(e["points"][0])
                self.dot(p, 3.1, RED, WHITE, .9)

    def cover(self, data):
        self.start("联合验收图册", "医院首层的多智能体协同设计",
                   "从建筑师的委托出发，核对空间组织、门洞和可通行路径，再沿同一组就诊与后勤任务复验局部调整。",
                   "研究版本     /     2026.12")
        v = data["F"]["review"]
        self.plan(v, (42, 113, 777, 550), layer="zone", bounds=extent(v, 4), bar=True)
        self.text(42, 78, "F    多组团综合医院   /   首层分区与开口    ·    急诊、医技、门诊及住院联系", 13, SEA, True)
        for i, (n, title, caption) in enumerate([
            (f"{len(set(data)-{'B2', 'L'}):02d}", "独立设计委托", "涵盖单入口、斜向场地及内部禁建区"),
            ("05", "协作角色", "策划、拓扑、平面、审查与设计统筹"),
            ("76", "两科门诊的复测任务", "包含对照路径，保留原服务对象"),
            ("01", "局部改案", "同时记录收益、行程增加和遗留冲突"),
        ]):
            y = 599 - 145*i
            self.text(854, y, n, 37, SEA, True)
            self.text(937, y+3, title, 17, INK, True)
            self.text(855, y-36, caption, 13, DIM)
            self.line([(855, y-64), (1158, y-64)], EDGE)

    def overview(self, data):
        self.start("01    /    委托与用地", "边界、入口与实际收纳的首层功能",
                   "红点表示已给定或假设场地中的入口锚点。虚线表示可建范围。各图按场地独立缩放，数字为首层平面占地和门诊患者平均室内行程。")
        for i, (key, run) in enumerate((k, data[k]) for k in sorted(data) if k not in ("B2", "L")):
            v = run["review"]
            x, y = 42+282*(i % 4), 416-302*(i//4)
            self.text(x, y+235, f"{key}    {run['name']}", 16, INK, True)
            self.site(v, (x, y+42, 266, 172))
            self.text(x, y+17, SITES[key], 12, SEA, True)
            self.text(x, y-7, f"{v['footprintM2']:,.0f} m²     /     {v['indoor']['patient']['meanM']:.1f} m", 12, DIM)

    def sheet(self, key, run):
        v = run["review"] | {"groups": run["ground_organization"]["intent"]["clinical"]}
        self.start("02    /    首层平面", f"{key}    {run['name']}   ·   {SITES[key]}",
                   run["commission"]["goal"], f"平面 r{run['sources']['floor_layout']}    /    审查 r{run['report_revision']}    ·    米")
        panel = (42, 130, 821, 536)
        project = run["design_brief"]["ground_program"]["case"]
        pt = self.plan(v, panel, bounds=extent(v, 2.3), layer="zone", bar=True)
        self.labels(v, pt, panel, zone=True)
        for e in v["entries"]:
            self.dot(pt(e["points"][-1]), 3.6, WHITE if e["proposed"] else RED, RED, 1.3)
        self.text(43, 101, "外门    ●  对应场地锚点     ○  方案增设           白色缺口   门洞或通口        蓝色线段   窗", 11, DIM)
        self.text(43, 76, "室内任务数     " + dimensions(v), 12, SEA, True)
        self.text(886, 645, "首层策划", 15, SEA, True)
        names = "   ".join(f"{k} {n}" for k, n in project["departments"].items())
        self.text(886, 612, names, 14, INK, True, limit=268)
        items = [("占地", f"{v['footprintM2']:,.1f} m²"), ("空间 / 开口", f"{len(v['rooms'])}  /  {len(v['openings'])}"),
                 ("门诊室内均程", f"{v['indoor']['patient']['meanM']:.1f} m"),
                 ("医护穿越候诊", f"{v['metrics']['staff_wait']} 条"), ("接触净物的污物路径", f"{v['metrics']['clean_pairs']} 条")]
        for i, (label, val) in enumerate(items):
            y = 574 - 30*i
            self.text(886, y, label, 12, DIM)
            self.text(1156, y, val, 13, INK, True, "right")
        self.line([(886, 431), (1158, 431)], EDGE)
        self.text(886, 403, "分区及空间数", 14, SEA, True)
        for i, (k, n) in enumerate(sorted(Counter(r["zone"] for r in v["rooms"]).items())):
            y = 374-25*i
            self.rect(887, y-1, 13, 13, mix(ZONE[k], .66))
            self.text(913, y, ZONES[k], 12)
            self.text(1156, y, n, 12, DIM, align="right")
        pick = run["floor_layout"]["delivery"]["candidate"]
        self.text(886, 76, f"选用候选 {pick}  /  {len(run['comparison'])}     ·     {len(v['issues'])} 条审查提示", 12, SEA, True)

    def structure(self, run):
        self.start("03    /    组织与选案", "B    先核对服务关系，再比较三种几何布置",
                   "同一份任务书设置全科五间、眼科四间，另设检验及药房。上图仅表示任务书与空间组织中的联系，距离由下游几何测量。")
        intent = run["ground_organization"]["intent"]
        names = dict(registration="挂号收费", waiting="候诊", consult="诊室", exam="检查",
                     counter="取药窗口", dispensing="调剂", medicine_store="药品储存",
                     draw="采血", specimen="标本接收", biochem="生化检验")
        chains = [["registration", "waiting", "consult", "exam"],
                  ["counter", "dispensing", "medicine_store"], ["draw", "specimen", "biochem"]]
        for j, chain in enumerate(chains):
            y = 612-76*j
            self.text(45, y, ["门诊", "药事", "检验"][j], 15, SEA, True)
            for i, k in enumerate(chain):
                x = 167+251*i
                if i:
                    assert [chain[i-1], k] in intent["adjacency"]
                    self.line([(x-72, y+6), (x, y+6)], DIM, 1.3)
                self.rect(x, y-19, 179, 50, mix([SEA, ZONE["Z05"], ZONE["Z03"]][j], .17))
                self.text(x+89, y, names[k], 15, INK, True, "center")
        self.line([(42, 404), (1158, 404)], EDGE)
        self.text(44, 362, "首轮候选实测", 17, INK, True)
        cols = [("候选", 66), ("门诊均程", 315), ("医护穿候诊", 514), ("洁污接触路径", 721),
                ("占地", 929), ("交通占比", 1130)]
        for label, x in cols:
            self.text(x, 312, label, 13, DIM, align="right" if x > 100 else "left")
        for i, row in enumerate(run["comparison"]):
            y = 268-46*i
            if not i:
                self.rect(43, y-12, 1115, 40, "#e1f1ec")
            values = [f"0{i+1}" + ("  选用" if not i else ""), f"{row['outpatient_m']:.2f} m",
                      row["staff_wait"], row["clean_pairs"], f"{row['area_m2']:,.2f} m²", f"{row['share']:.2%}"]
            for (_, x), value in zip(cols, values):
                self.text(x, y, value, 14, SEA if not i else INK, not i, "right" if x > 100 else "left")
        self.text(44, 117, "候选 1 的门诊行程最短。候选 2 占地更小，交通比例较低，接触净物流的污物路径也少一条。", 15, INK, True)
        self.text(44, 82, "初版优先照顾患者行程，保留候选 1。随后以同一组就诊任务检验局部修改能否改善后勤和医护组织。", 13, DIM)

    def routes(self, run):
        self.start("04    /    分流审查", "B    从建筑外门开始量，污物路径量到外门为止",
                   "每幅图只画本类最长的室内任务。圆点标出建筑外门。标题中的平均值使用该类全部任务，室外接近段另计。")
        v = run["review"]
        for i, role in enumerate(ROLES):
            x, y = 42+570*(i % 2), 392-309*(i//2)
            row = v["indoor"][role]
            route = max((r for r in v["routes"] if r["role"] == role), key=lambda r: r["indoorM"])
            name, color = FLOW[role]
            self.text(x, y+260, f"{name}   /   {row['count']} 条", 15, color, True)
            self.text(x+542, y+260, f"平均 {row['meanM']:.1f} m      最长 {row['maxM']:.1f} m", 13, INK, True, "right")
            self.plan(v, (x, y+26, 542, 220), bounds=extent(v), selected=[route["id"]], indoor=True)
            self.text(x, y+4, f"{route['id']}     ·     经 {len(route['doorIds'])} 个开口记录     /     另计室外 {route['outdoorM']:.1f} m", 11, DIM)

    def detail(self, run):
        self.start("05    /    几何复核", "从全科候诊到后勤外门",
                   "墙体、柱位、门扇、开启弧与家具占位均来自调整版平面。编号对应右侧空间，面积取各房间的净使用面积记录。")
        plan, v = run["floor_layout"]["plan"], run["review"]
        assert not v["frame"]["basis"]
        chosen = [r for r in plan["rooms"] if r["group"] == "全科"]
        x1, y1, x2, y2 = bound([p for r in chosen for p in (r["box"][:2], r["box"][2:])], 1.6)
        panel = (42, 110, 792, 555)
        pt = self.plan(v, panel, bounds=(x1, y1, x2, y2), indoor=True)
        self.c.saveState()
        clip = self.c.beginPath()
        clip.rect(*panel)
        self.c.clipPath(clip, stroke=0)

        def box(b, edge, fill):
            l, m, r, t = b
            self.line([pt(p) for p in [(l,m), (r,m), (r,t), (l,t)]], edge, .45, fill)

        for item in plan["furniture"]:
            box(item["box"], "#7d988f", "#d8e3dc")
        path = self.c.beginPath()
        for polygon in shape(plan["solid"]).geoms:
            for ring in [polygon.exterior, *polygon.interiors]:
                path.moveTo(*pt(ring.coords[0]))
                for pair in ring.coords[1:]:
                    path.lineTo(*pt(pair))
                path.close()
        self.c.setFillColor(INK)
        self.c.drawPath(path, stroke=0, fill=1, fillMode=0)
        for column in plan["grid"]["columns"]:
            box(column["box"], SEA, SEA)
        for op in plan["doors"]:
            for leaf in op["leaves"]:
                self.line([pt(leaf["hinge"]), pt(leaf["tip"])], RED, .95)
                self.line(list(map(pt, leaf["arc"])), RED, .45)
        for win in plan["windows"]:
            self.line(list(map(pt, win["segment"])), "#285eb1", 1.7)
        self.c.restoreState()
        self.text(864, 644, "全科单元", 15, SEA, True)
        self.text(1156, 644, "净面积   m²", 12, DIM, align="right")
        selected = [r for r in chosen if r["id"].startswith("brief:")]
        for i, r in enumerate(sorted(selected, key=lambda item: item["id"])):
            l, m, u, t = r["box"]
            p = pt(((l+u)/2, (m+t)/2))
            self.dot(p, 9.4, WHITE, SEA, 1.1)
            self.text(p[0], p[1]-3.2, f"{i+1:02d}", 9, SEA, True, "center")
            y = 609-30*i
            self.text(865, y, f"{i+1:02d}", 11, SEA, True)
            self.text(909, y, r["name"], 13)
            self.text(1156, y, f"{r['net']:.2f}", 13, INK, True, "right")
        scale = pt((5, 0))[0] - pt((0, 0))[0]
        self.line([(44, 81), (44+scale, 81)], INK, 2)
        self.text(54+scale, 77, "5 m", 11)
        self.text(260, 77, "深色墙体    /    绿色柱位    /    红色门扇与开启弧    /    蓝色外窗    /    浅灰绿家具占位", 12, DIM)
        self.text(1156, 77, "B   /   r2", 12, SEA, True, "right")

    def close_up(self, data):
        self.start("05    /    局部修订", "眼科分诊与治疗室新增接入廊",
                   "蓝线为前往眼科分诊、治疗室的两条医护路径。橙红色覆盖段标出审查发现的候诊穿越。两图使用同一坐标范围及比例。")
        for i, tag in enumerate(("B", "B2")):
            x = 42+569*i
            v = data[tag]["review"] | {"groups": ["眼科"]}
            ids = ["staff/25", "staff/26"]
            issues = [r for r in v["issues"] if r["code"] == "staff_wait" and set(ids) & set(r["routeIds"])]
            self.text(x, 643, ["初版   /   r1", "局部调整   /   r2"][i], 18, [RED, SEA][i], True)
            self.text(x+546, 644, f"本处穿候诊 {len(issues)} 条", 13, DIM, align="right")
            panel = (x, 183, 546, 436)
            pt = self.plan(v, panel, bounds=(63, 21.6, 84, 38.4), selected=ids,
                           issues=issues, bar=True, indoor=True)
            self.labels(v, pt, panel, detail=True)
        self.text(42, 137, "局部处理保留原诊室和服务任务。新增接入廊宽 2.70 m，分诊与治疗室调整开门位置。", 16, INK, True)
        self.text(42, 99, "另一处调整改变了全科后勤廊沿线房间的顺序。受开门面与外运出口位置限制，全科候诊穿越及部分洁污接触仍需处理。", 13, DIM)

    def balance(self, data):
        self.start("06    /    同口径复验", "医护穿候诊减少两条，平均室内行程增加 1.20 m",
                   "两版各保留 76 条任务，含集中柜台对照与补充任务。服务对象和任务覆盖一致。仅比较本次实测，不能推及其他医院。")
        a, b = [data[k]["review"] for k in ("B", "B2")]
        for x, s in zip((42, 317, 455, 593), ("核验项目", "初版", "调整后", "变化")):
            self.text(x, 645, s, 14, DIM, True, "right" if x > 100 else "left")
        rows = [("医护穿候诊 / 条", lambda r: r["metrics"]["staff_wait"], 0),
                ("污物路径接触净物流 / 条", lambda r: r["metrics"]["clean_pairs"], 0),
                ("门诊均程 / m", lambda r: r["indoor"]["patient"]["meanM"], 2),
                ("医护均程 / m", lambda r: r["indoor"]["staff"]["meanM"], 2),
                ("污物均程 / m", lambda r: r["indoor"]["waste"]["meanM"], 2),
                ("医患共线 / m", lambda r: r["contacts"][0]["sharedM"], 2),
                ("首层占地 / m²", lambda r: r["footprintM2"], 2),
                ("交通占比 / %", lambda r: 100*r["metrics"]["share"], 3)]
        for i, (label, f, n) in enumerate(rows):
            y = 591-53*i
            self.line([(43, y+32), (598, y+32)], EDGE)
            self.text(43, y, label, 13)
            for x, v in ((317, a), (455, b)):
                self.text(x, y, f"{f(v):.{n}f}", 14, INK, True, "right")
            diff = f(b)-f(a)
            self.text(593, y, f"{diff:+.{n}f}" if diff else "持平", 14,
                      RED if diff > 0 else SEA if diff < 0 else DIM, True, "right")
        self.text(660, 645, "调整后的遗留问题", 16, SEA, True)
        issues = [r for r in b["issues"] if r["code"] in ("staff_wait", "clean_soiled_contact")]
        self.plan(b, (658, 285, 500, 329), bounds=extent(b), issues=issues, indoor=True, bar=True)
        self.text(659, 247, "橙色空间与红色标记定位医护穿候诊、洁污接触。", 13, DIM)
        self.text(659, 214, "仍有 3 条医护路径经过全科候诊。", 14, INK, True)
        self.text(659, 181, "共线长度按医患两类室内路径的并集求交。", 13, DIM)
        self.line([(42, 148), (1158, 148)], EDGE)
        self.text(42, 108, "复验中 3 项原问题消失，13 项仍存在，没有新增项。共线与交点提示需复查的位置，尚不能据此判定院感或疏散合规。", 14, INK, True)

    def prediction(self, run):
        v = run["review"]
        pred = run["prediction"]
        result = run["realization"]["global"]
        self.start("08    /    同输入专项", "GCN 的关系建议有多少在平面中实现",
                   "复用 B 的场地与科室需求，在独立项目重新策划和试排。仅统计筛选后的全局建议。模型得分用于排序，不能据此认定应当开门。")
        panel = (42, 253, 670, 384)
        pt = self.plan(v, panel, bounds=extent(v), indoor=True, bar=True)
        links = [r for r in result["outcomes"] if r["status"] == "direct"]
        for link in links:
            for key in link["door_ids"]:
                door = next(d for d in v["openings"] if d["id"] == key)
                a, b = list(map(pt, door["points"]))
                self.dot(((a[0]+b[0])/2, (a[1]+b[1])/2), 8, WHITE, RED, 2)
                self.line([a,b], RED, 2.5)
        names = {r["id"]: r["name"] for r in v["rooms"]}
        self.text(42, 661, "L    选定平面及实际直接开门位置", 15, SEA, True)
        self.text(755, 661, "全局建议与实测", 15, SEA, True)
        for i, (title, value) in enumerate([("模型输入空间", pred["nodes"]), ("打分空间对", pred["scored_pairs"]),
                                            ("进入复核的建议", result["total"]), ("实际直接开门", result["direct"]),
                                            ("有共同边界，未开门", result["adjacent_only"]),
                                            ("未相邻", result["remote"])]):
            y = 607-58*i
            self.text(756, y, title, 14, DIM)
            self.text(1156, y, f"{value:,}", 19, SEA if i==3 else INK, True, "right")
            self.line([(755, y-19), (1156, y-19)], EDGE)
        if links:
            pair = links[0]
            self.text(43, 211, f"红圈标示建议中有直接开口的关系。实测示例为{names[pair['a']]}与{names[pair['b']]}。", 14, INK, True)
        self.text(43, 160, "读图限制", 15, SEA, True)
        self.text(43, 124, "直接开门的比例较低。未相邻的空间仍可能经走廊连通。是否需要增设门洞，应结合服务对象和分流要求判断。", 14, DIM)
        self.text(43, 87, "两次委托的模型判断与生成条件不完全相同，未控制全部变量，不能据此评价 GCN 的预测准确率或因果效果。", 13, DIM)

    def team(self, run):
        self.start("07    /    协作与证据", "B    从新委托到历史重选，四版平面对应两组几何",
                   "左侧只统计初版真实模型回执。右侧记录同一项目的六轮交互。步数用尽后的追加运行合并至原轮次。")
        events = [e for s in run["stages"] for e in s["events"]]
        roles = [("lead", "统筹", "委派、独立测量与交付"), ("analyst", "策划", "五间全科、四间眼科与辅助用房"),
                 ("topology", "拓扑", "入口服务与分区偏好"), ("layout", "平面", "三案比较、选案与几何测量"),
                 ("reviewer", "审查", "按外门与通路独立复核")]
        self.text(43, 642, "初版协作记录", 17, SEA, True)
        self.text(580, 641, "占比与模型完成次数", 12, DIM, align="right")
        for i, (k, title, action) in enumerate(roles):
            y = 580-80*i
            n = sum(e["kind"] == "model_finished" and e.get("agent") == k for e in events)
            self.text(43, y, title, 15, INK, True)
            self.text(111, y, action, 13, DIM)
            self.rect(373, y+2, 145, 8, EDGE)
            self.rect(373, y+2, 145*n/run["calls"], 8, SEA)
            self.text(580, y, n, 16, SEA, True, "right")
            self.line([(44, y-23), (580, y-23)], EDGE)
        self.rect(636, 171, 522, 499, PALE)
        stages = [("生成", "r1    接受候选 1，记录初版问题"), ("修订", "r2    增补眼科接入廊，调整全科后勤"),
                  ("比较", "只读取成果，比较两版"), ("恢复", "r3    重测初版，恢复 r1 几何"),
                  ("重选", "r4    重测改案，恢复 r2 几何"), ("核对", "确认现行版本，保留遗留问题")]
        for i, (k, text) in enumerate(stages):
            y = 615-78*i
            self.text(665, y, f"0{i+1}    {k}", 14, SEA, True)
            self.text(785, y, text, 14)
        self.text(43, 189, f"首轮共 {run['calls']} 次模型完成回执，累计 {run['design_seconds']:.1f} 秒。", 13, DIM)
        self.text(43, 119, "判读边界", 16, INK, True)
        self.text(43, 83, "模型复述曾将全科的剩余穿行误指向眼科。图册以逐条路径、门洞及版本绑定的正式报告为依据。路径覆盖次数不能推断客流密度。", 13, DIM)


def main():
    data = read_archive()
    book = Book(PDF)
    book.c.setTitle("MediPlan V2  |  医院首层的多智能体协同设计")
    book.cover(data)
    book.overview(data)
    for key in sorted(data):
        if key not in ("B2", "L"):
            book.sheet(key, data[key])
    book.structure(data["B"])
    book.routes(data["B"])
    book.detail(data["B2"])
    book.close_up(data)
    book.balance(data)
    book.team(data["B"])
    if "L" in data:
        book.prediction(data["L"])
    book.c.save()
    print(PDF, book.page)


if __name__ == "__main__":
    main()
