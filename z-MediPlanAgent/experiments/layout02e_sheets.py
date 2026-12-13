"""A3 vector drawings generated only from the geometry, audit and measured portal routes."""
from collections import Counter
from pathlib import Path
import sys

from shapely import LineString, union_all

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.layout_evidence import read, shape
from experiments.layout02d_sheets import (FACTOR, PALETTE, INK, SUB, BLUE, category, locator, outline,
                                         rect, line, text, svg, scale, legend)

RED = "#a84022"
COLORS = {"patient":"#00856c", "staff":"#335597", "clean_supply":"#8867a2","soiled_material":RED}
USES = {"lane":("室内留空","#f2f7fa"),"desk":("问诊","#f7d086"),"bed":("查体","#8fd3c2"),
        "washing":("洗手操作","#bdd6ec"),"basin":("盆","#fdfdfd")}
SETS = [
    ("main/formal17/straight0/PU","直廊与集中工作区","护士站和洁物间靠近入口。诊室两侧开口位于同一端，诊疗与检查分别候诊。"),
    ("main/formal17/turn0/PU","工作廊转向东端","受控通道向南转折后服务护士站和洁物间。比较前页医护均程与新增的走廊面积。"),
    ("checks/formal17/straight0/end","普通诊室移到排端","诊室 3 取得一段临外边界，青绿色沿线标示临外机会。没有推定开窗或采光合格。"),
    ("main/formal21/straight0/PU","三入口贴边与直廊","两处西向入口与东侧污物出口均到达可建网格边界。观察医护工作面及转运段总长。"),
    ("main/formal21/straight8/PU","直廊与室外接驳","三处入口均允许内退至多 8 m，锚点不变。图中为实际求解位置。"),
    ("main/formal21/turn8/PU","双折廊与转向检查组","检查组转为纵向，公共廊和医护廊各保持一个连通空间，灰蓝色工作廊在西端转向。"),
    ("checks/formal21/straight8/cap","总走廊面积压至 90 m²","总量满足试验上限。公共、医护、污物三段的面积仍明显偏离各自目标。"),
    ("checks/formal21/turn8/end","双折廊与端部诊室","保留检查组方向和原有门对关系，沿候诊界面重排诊室与处置室。"),
    ("main/formal17/turn0/PU","17 实例  /  廊内通行轨迹","各条折线为实算开口中心及 1.2 m 通行带的中心路径，只显示走廊内的部分。"),
    ("main/formal21/turn8/PU","21 实例  /  廊内通行轨迹","医护、洁供与污物路径在同一工作廊中部分重合，重叠线条受绘制顺序影响。"),
    ("checks/formal17/straight0/end","诊室与候诊试排","三间诊室分别核对两处开口、问诊、查体与洗手位置。候诊座位与路径的避让仅用于概念试排。"),
]


def frame(ix, title, note, label):
    return [rect(65,51,10,113,BLUE),text(98,79,"MEDIPLAN    /    LAYOUT  02E      +      "+label,22,BLUE,600),
            text(95,146,title,43,INK,700),text(2035,94,f"02E   —   {ix:02d}",32,INK,600,"end"),
            text(2035,144,"交通骨架与空间使用约束实验",21,SUB,500,"end"),
            line(65,191,2035,191,2),text(66,244,note,22,SUB)]


def footer(code, scale_note):
    return [line(65,1325,2035,1325,2),text(66,1380,code,20,BLUE,600),
            text(66,1420,"概念净空间图   /   未计墙厚、门扇与设备构造。未核采光、消防、无障碍及院感合规。",18,SUB),
            text(2035,1398,scale_note,21,INK,600,"end")]


def intervals(room):
    # Anchor the label inside the longest horizontal arm of a composite corridor.
    ys = sorted(set(y for _,y in room.exterior.coords))
    cuts = []
    for a,b in zip(ys,ys[1:]):
        level = (a+b)/2
        section = room & LineString([(-1,level),(100,level)])
        x,_,u,_ = section.bounds
        cuts.append((x,a,u,b))
    return max(cuts,key=lambda r:r[2]-r[0])


def name_tag(s, name, bounds, project):
    x,y,u,v = bounds
    tx,ty = project((x+u)/2,(y+v)/2)
    width,height = (u-x)*FACTOR,(v-y)*FACTOR
    split = 3 if s["name"] in {"医护兼洁供入口","采样室","处置室"} else 2
    if name=="入口服务交通区":
        split = 4
    names = [name]
    if width < len(name)*15+9 and height>79 and len(name)>=5:
        names = [name[:split],name[split:]]
    size = min(18,(width-8)/max(map(len,names)),(height-8)/(1.22*(len(names)+1)))
    words = names+[f'{s["area_m2"]:.2f}']
    return "".join(text(tx,ty+(i-len(names)/2)*size*1.16+size*.34,label,
                        size if i<len(names) else min(size,15),INK if i<len(names) else SUB,550,"middle")
                   for i,label in enumerate(words))


def activities(fit, project, large=False):
    result = []
    for key,(name,fill) in USES.items():
        x,y,u,v = fit[key]
        a,b = project(x,v)
        p,q = project(u,y)
        result.append(rect(a,b,p-a,q-b,fill,SUB,1.6 if large else .9))
        if large or key in ("desk","bed"):
            result.append(text((a+p)/2,(b+q)/2+5,name,20 if large else 13,INK,600,"middle"))
    return result


def drawing(folder, ix, cx, cy):
    audit, layout = read(folder/"audit.json"),read(folder/"floor_layout.json")
    usage = read(folder/"usage.json")
    rooms = {s["id"]:shape(s) for s in layout["spaces"]}
    footprint = union_all(list(rooms.values()))
    x,y,u,v = footprint.bounds
    assert audit["status"]=="passed" and not footprint.interiors
    def project(i,j):
        return cx+(i-(x+u)/2)*FACTOR,cy-(j-(y+v)/2)*FACTOR

    left,top = project(x,v)
    right,bot = project(u,y)
    items = [line(left,top-36,right,top-36,1,SUB),line(left-36,top,left-36,bot,1,SUB),
             text(cx,top-45,f"{(u-x)*1000:.0f}",17,SUB,500,"middle"),
             text(left-46,cy,f"{(v-y)*1000:.0f}",17,SUB,500,"middle",-90)]
    for a in (left,right):
        items.extend([line(a,top-46,a,top-12,1,SUB),line(a-6,top-30,a+6,top-42,2)])
    for b in (top,bot):
        items.extend([line(left-46,b,left-12,b,1,SUB),line(left-42,b+6,left-30,b-6,2)])
    count = Counter(s["name"] for s in audit["spaces"])
    paths = ix in (9,10)
    exterior = []
    for s in audit["spaces"]:
        k = s["id"]
        room = rooms[k]
        name = s["name"] + (" "+k.split(":")[-1] if count[s["name"]]>1 else "")
        items.append(outline(room.exterior,project,PALETTE[category(s)] if not paths else "#eef3f4",INK,3.2))
        if s["type"]=="consultation" and not paths:
            for edge in getattr((room.boundary & footprint.boundary),"geoms",[room.boundary & footprint.boundary]):
                if edge.length>.5:
                    exterior.append(line(project(*edge.coords[0])[0],project(*edge.coords[0])[1],
                                         *project(*edge.coords[-1]),8,"#059773"))
        if paths and s["type"]=="corridor":
            continue
        if ix==11 and usage["rooms"].get(k):
            items.extend(activities(usage["rooms"][k],project))
            continue
        bounds = room.bounds if room.equals(room.envelope) else intervals(room)
        if ix==11 and k in usage["waiting"]:
            for a,b,c,d in usage["waiting"][k]["seats"]:
                items.append(rect(*project(a,d),(c-a)*FACTOR,(d-b)*FACTOR,"#b1d1c8",BLUE))
            if k=="brief:diagnostic_wait:1":
                bounds = (bounds[0]+1.2,*bounds[1:])
        items.append(name_tag(s,name,bounds,project))
    items.append(outline(footprint.exterior,project,"none",INK,5.6))
    items.extend(exterior)
    for door in audit["openings"]:
        a,b = [project(*pt) for pt in door["segment_m"]]
        items.extend([line(*a,*b,7,"white"),line(*a,*b,1.7,BLUE,"4 3")])
        dx,dy = (4,0) if a[0]==b[0] else (0,4)
        for i,j in (a,b):
            items.append(line(i-dx,j-dy,i+dx,j+dy,2))
        if door["to_id"] is None:
            i,j = project(*door["midpoint_m"])
            sign = 1 if i < project(rooms[door["from_id"]].centroid.x,0)[0] else -1
            items.append(f'<path d="M{i-sign*5},{j} l{-sign*19},-9 v18Z" fill="{BLUE}"/>')
    if paths:
        for leg in usage["corridors"]["segments"]:
            pts = [project(*point) for point in leg["points"]]
            for a,b in zip(pts,pts[1:]):
                items.append(line(*a,*b,3.5,COLORS[leg["kind"]]))
    return "".join(items)


def sheet(root, ix, data, metrics):
    name,title,subtitle = data
    path = name+"/2029"
    row = metrics[path]
    folder = root/path
    items = frame(ix,title,subtitle,f'{row["case"]} 个空间实例')
    items.extend([drawing(folder,ix,882,741),line(1685,223,1685,1290,1.2,SUB),
                  text(1720,248,"场地与室外接驳",22,INK,600),locator(folder,1720,276),
                  text(1720,554,"浅色为可建范围   /   缩图",17,SUB)])
    values = [("空间并集","area","m²"),("净面积绝对偏差和","E","m²"),("走廊合计","traffic","m²"),
              ("医护工作通道","work","m²"),("患者室内均程","patient","m"),("医护室内均程","staff","m"),
              ("患者室内 P90","p90","m"),("通过限定试排的诊室","fit","/ 3")]
    for i,(label,key,unit) in enumerate(values):
        y = 610+83*i
        number = str(row[key]) if key=="fit" else f"{row[key]:.2f}"
        items.extend([line(1720,y-18,2025,y-18,1,"#b5c8cd"),text(1720,y+7,label,17,SUB),
                      text(1720,y+42,number+" "+unit,26,INK,600)])
    if ix in (9,10):
        for i,(key,label) in enumerate(zip(COLORS,["患者","医护","洁供","污物"])):
            x = 69+225*i
            items.extend([line(x,1230,x+54,1230,5,COLORS[key]),text(x+70,1237,label,19)])
        note = "线条显示经过走廊的指定路径，未按频率加权。右栏均程沿用 02A 室内路径口径。"
    elif ix==11:
        for i,(key,(label,fill)) in enumerate(USES.items()):
            x = 69+210*i
            items.extend([rect(x,1220,39,21,fill,SUB),text(x+55,1239,label,18)])
        note = "候诊厅方格为沿墙单排试摆位置。诊室的洗手与家具活动区详见第 12 页。"
    else:
        items.append(legend(1240))
        note = "三角为出入口，墙线断口与虚线为 1.2 m 实算开口。房间下方为净面积。所有方案保持场地方向。"
    items.extend([scale(1455,1178),text(70,1290,note,18,SUB)])
    items.extend(footer(f'{name}     /     种子 2029     ·     {row["hash"][:12]}',
                        "A3   /   1∶150    ·    尺寸 mm    ·    面积 m²"))
    return svg(2100,1485,"".join(items))


def detail(root):
    key = "brief:exam:3"
    items = frame(12,"同一间诊室，两种开口位置","使用既有共墙调整开口方向和位置。诊室边界、两个相邻空间及正式直通关系均未改变。","17 个空间实例   /   局部复验")
    for i,kind in enumerate(("original","repaired")):
        path = root/"corner/0"/kind
        data, audit = read(path/"floor_layout.json"), read(path/"audit.json")
        portal = read(path/"usage.json")["rooms"][key]
        room = next(shape(s) for s in data["spaces"] if s["id"]==key)
        x,y,u,v = room.bounds
        origin = 170+i*785
        def project(a,b):
            return origin+125*(a-x), 447+125*(v-b)

        items.extend([text(origin-20,330,["01   最长共墙居中开口","02   改用对侧共墙，移到同一端"][i],25,INK,600),
                      rect(origin-20,366,475,81,PALETTE["受控交通"]),rect(origin+375,447,80,688,PALETTE["受控交通"]),
                      rect(origin-20,1135,475,72,PALETTE["公共交通"]),
                      text(origin+189,414,"工作通道",21,INK,500,"middle"),text(origin+189,1182,"患者通道",21,INK,500,"middle"),
                      outline(room.exterior,project,"#f9faf9",INK,4)])
        if portal:
            items.extend(activities(portal,project,True))
        else:
            items.extend([text(origin+188,761,"普通诊室 3",28,INK,600,"middle"),
                          text(origin+188,810,"3.00 × 5.50 m",23,INK,500,"middle"),
                          text(origin+188,857,"限定试排未通过",20,RED,500,"middle")])
        items.append(outline(room.exterior,project,"none",INK,4))
        for op in audit["openings"]:
            if key not in (op["from_id"],op["to_id"]):
                continue
            a,b = (project(*p) for p in op["segment_m"])
            items.extend([line(*a,*b,8,"white"),line(*a,*b,2.4,BLUE,"6 4")])
    items.append(line(1560,321,1560,1196,1,SUB))
    for i,(label,value) in enumerate([("两处开口","各 1.20 m"),("问诊活动区","1.65 × 1.85 m"),
                                      ("单侧查体区","1.55 × 2.80 m"),("盆体试设","0.45 × 0.60 m"),
                                      ("洗手操作区","1.30 × 0.80 m"),("室内留空带","宽 1.20 m")]):
        items.extend([text(1610,415+i*130,label,22,SUB),text(1610,465+i*130,value,29,INK,600)])
    items.extend([text(70,1287,"着色通道仅表示相邻侧。两门正对的视线、洗手给排水及遮挡尚待设计。活动区按试验尺寸绘制。",21,SUB)])
    items.extend(footer("corner / 0   ·   仅改变开口 010、011     /     种子 2029","A3   /   诊室 1∶40    ·    尺寸 m"))
    return svg(2100,1485,"".join(items))


def main(root):
    dest = root/"sheets"
    dest.mkdir(exist_ok=True)
    metrics = {v["run"]:v for v in read(root/"metrics.json")}
    pages = [sheet(root,i,entry,metrics) for i,entry in enumerate(SETS,1)]+[detail(root)]
    for i,page in enumerate(pages,1):
        (dest/f"{i:02d}.svg").write_text(page,encoding="utf-8")
    style = ('@page{size:420mm 297mm;margin:0}body{margin:0;background:#ccc}'
             'section{break-after:page;width:420mm;height:297mm}section:last-child{break-after:auto}'
             'svg{width:100%;height:100%;display:block}@media screen{section{margin:24px auto;max-width:100%;height:auto}}')
    html = '<!doctype html><meta charset="utf-8"><title>Layout 02E</title><style>'+style+'</style>'
    html += "".join(f"<section>{s}</section>" for s in pages)
    (dest/"atlas.html").write_text(html,encoding="utf-8")


if __name__=="__main__":
    main(Path(sys.argv[1]))
