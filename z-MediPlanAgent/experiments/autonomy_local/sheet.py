"""Render one selected floor after independent geometry and access readback."""
import json
from pathlib import Path
import sqlite3
import sys
from collections import Counter
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from shapely import box, union_all
from layout_engine.validation import measure
from layout_engine.floor_check import clear_widths, passage_errors
from layout_engine.site import domain, redline, approach_face
from tools.floor_input import checked_graph
from .feedback import duty_routes


def verify(folder):
    db = sqlite3.connect((folder/"trial.db").as_uri()+"?mode=ro", uri=True)
    def get(key):
        return json.loads(db.execute("SELECT data FROM evidence WHERE name=?",(key,)).fetchone()[0])
    selection = get("selection")
    if not selection:
        raise ValueError("no admitted plan")
    source = get("source")
    b = get("brief")
    p = get("input")
    rec = get(selection[-1])
    d = rec["intent"]
    g = checked_graph(b,d["graph"],d["sizes"])
    duty_routes(g)
    plan = rec["result"]["review"]["plan"]
    check = measure(p,d,plan)
    errors = check["errors"]+passage_errors(plan,g,d["sizes"])
    assert not errors,errors
    assert len(plan["doors"])==len(set(x["id"] for x in plan["doors"]))
    assert {x["id"] for x in plan["doors"]}<=set(check["verified"])
    assert set(check["areas"])==set(g["nodes"])==set(plan["boxes"])
    assert all(check["areas"][k]>=v["minimum"] for k,v in source["rooms"].items())
    assert {t["id"]:len(t["stops"])-1 for t in p["trips"]}=={k:len(v) for k,v in check["legs"].items()}
    assert p==b["problem"] and p["gross"][0]<=check["footprint"]<=p["gross"][1]
    print(selection,check["plan_id"],check["footprint"],check["posts"])
    print(Counter(e["kind"] for e in plan["doors"]),clear_widths(plan,g))
    from itertools import pairwise
    from layout_engine.clinical_access import role
    used = set()
    for trip in p["trips"]:
        who = role(trip["role"])
        for leg in check["legs"][trip["id"]]:
            for a,z in pairwise(leg):
                matches = [e for e in plan["doors"] if who in e["roles"] and
                           {a,z}=={e["a"],("$" if e["kind"]=="window" else "")+e["b"]}]
                assert len(matches)==1,(a,z)
                used.add(matches[0]["id"])
    assert p["rooms"].keys()<=check["levels"]["staff@staff"].keys()
    print("legs",check["legs"])
    print("unused openings", sorted(set(check["verified"])-used))
    db.close()
    return p,g,plan,check


def draw(folder):
    p,g,plan,check = verify(folder)
    pdfmetrics.registerFont(TTFont("cn","C:/Windows/Fonts/Deng.ttf"))
    pdfmetrics.registerFont(TTFont("bold","C:/Windows/Fonts/Dengb.ttf"))
    c = Canvas(str(folder/"S.pdf"),pagesize=(1370,950))
    c.setTitle("社区医疗中心 · 首层平面研究")
    ink,teal,slate,white = "#18333d","#007d76","#55727a","#ffffff"
    def text(x,y,t,size=12,color=ink,bold=False,center=False):
        c.setFillColor(HexColor(color))
        c.setFont("bold" if bold else "cn",size)
        (c.drawCentredString if center else c.drawString)(x,y,t)
    def line(a,b,color=ink,w=1):
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(w)
        c.line(*a,*b)
    def rect(x,y,w,h,color):
        c.setFillColor(HexColor(color))
        c.rect(x,y,w,h,stroke=0,fill=1)
    def xy(x,y):
        return 53+21*x,65+21*y
    def poly(shape,color,width):
        pts = [xy(*v) for v in shape.exterior.coords]
        for a,b in zip(pts,pts[1:]):
            line(a,b,color,width)
    rect(0,0,1370,950,white)
    text(48,894,"社区医疗中心   /   首层平面",28,ink,True)
    text(48,864,"S    ·    冻结房表研究模拟     /     纯本地算法试验     /     非施工图",14,slate)
    line((48,841),(1328,841),ink,1.5)
    line((1100,65),(1100,820),"#c3d0d3")
    poly(redline(p),"#8da4a9",1.25)
    c.setDash(5,4)
    poly(domain(p),"#60a490",1)
    c.setDash()
    labels = p["layout_site"]["entrance_anchors"]
    for road in p["layout_site"]["roads"]:
        pts = list(redline(p).exterior.coords)
        a,b = pts[road["edge"]:road["edge"]+2]
        x,y = xy((a[0]+b[0])/2,(a[1]+b[1])/2)
        c.saveState()
        c.translate(x,y)
        if a[0]==b[0]:
            c.rotate(90)
        text(0,9 if a[0]==b[0] and a[0]==0 else -18 if a[0]==b[0] else 6,
             road["name"]+"   "+str(road["width"])+" m",12,slate,False,True)
        c.restoreState()
    palettes = {"Z01":"#f7e9cb","Z02":"#d7edf1","Z03":"#dfebfb","Z04":"#f8deda",
                "Z05":"#eadff4","Z08":"#e1efd9","Z11":"#e1e4ee","Z12":"#e4e5e4","Z13":"#e4e5e4"}
    for k,(x,y,u,v) in plan["boxes"].items():
        node = g["nodes"][k]
        color = palettes.get(p["rooms"].get(k,{}).get("zone"),"#fdf5df" if node["group"]=="public" else "#e9efef")
        rect(*xy(x,y),(u-x)*21,(v-y)*21,color)
    for r in plan["boxes"].values():
        poly(box(*r),ink,2.6)
    poly(union_all([box(*v) for v in plan["boxes"].values()]),ink,4.4)
    for e in plan["doors"]:
        axis = e["axis"]
        x,y = xy(*e["point"])
        w = 21*e["width"]/2
        a,b = (x-axis*w,y-(1-axis)*w),(x+axis*w,y+(1-axis)*w)
        line(a,b,white,5)
        if e["kind"]=="window":
            line(a,b,"#bc640e",4)
        elif e["kind"]=="door":
            line(a,b,teal if "patient" in e["roles"] else "#7a5486",2.2)
        elif e["kind"]=="interface":
            gate = e["anchor"]
            side = approach_face(p,gate)
            dx,dy = [(-1,0),(0,-1),(1,0),(0,1)][side]
            tip = x+4*dx,y+4*dy
            line(tip,(x+29*dx,y+29*dy),teal,2)
            for z in (-1,1):
                line(tip,(x+13*dx+z*5*dy,y+13*dy+z*5*dx),teal,2)
            title = next(i["label"] for i in labels if i["id"]==gate)
            text(x+(35+len(title)*5.5)*dx,y+38*dy-4,title,11,teal,True,True)
    for a,b in plan["columns"]:
        x,y = xy(a,b)
        rect(x-3.8,y-3.8,7.6,7.6,"#0e252b")
    for k,(x,y,u,v) in plan["boxes"].items():
        node = g["nodes"][k]
        a,b = xy((x+u)/2,(y+v)/2)
        size = min(13,((u-x)*21-10)/len(node["name"]))
        text(a,b+3,node["name"],size,ink,True,True)
        text(a,b-12,f"{k}   {check['areas'][k]:.1f}",min(10,(u-x)*2.7),slate,False,True)
    text(1130,789,"01    /    设计任务",16,teal,True)
    text(1130,745,f"{check['footprint']:.2f}  m²",25,ink,True)
    text(1130,720,"建筑面积    /    目标 600 至 900 m²",11,slate)
    text(1130,685,f"{len(p['rooms'])} 间功能房    ·    {len(labels)} 个入口",13)
    text(1130,659,f"任务房间净面积下限合计  {p['brief']['room_net']} m²",12)
    text(1130,633,f"高峰到达  {p['brief']['peak_hour']} 人/时    ·    大厅 ≥ {p['brief']['lobby']} m²",12)
    text(1130,574,"02    /    离线复核",16,teal,True)
    totals = Counter(e["kind"] for e in plan["doors"])
    for i,t in enumerate([f"{totals['door']} 处门、{totals['open']} 处敞口、{totals['window']} 处窗口",
                          f"{len(check['legs'])} 条给定行程，{sum(map(len,check['legs'].values()))} 段可达",
                          f"柱边最小连续净宽  {min(clear_widths(plan,g).values()):.2f} m",
                          f"{len(plan['columns'])} 个支点，最大柱距 {check['posts']['max_bay']:.2f} m",
                          "未分配内隙  0 m²"]):
        text(1130,539-i*26,t,12)
    text(1130,373,"03    /    图例",16,teal,True)
    for i,(color,name) in enumerate([(teal,"患者通行门"),("#7a5486","受控工作门"),("#bc640e","服务窗口，不通行"),("#60a490","可建范围"),("#8da4a9","用地红线")]):
        y = 338-i*26
        if i==3:
            c.setDash(5,4)
        line((1130,y),(1160,y),color,2)
        c.setDash()
        text(1175,y-4,name,12)
    text(1130,193,"房间下行标注编号及净面积（m²）",11,slate)
    text(1130,166,"敞口留白，黑方块为支点。",11,slate)
    text(1130,139,"连通复核仅覆盖任务书指定行程。",11,slate)
    text(1130,112,"结构、消防及工艺待专业复核。",11,slate)
    text(44,25,"本地 Frequency 候选  /  接面与柱网联合求解    ·    单层研究模拟",12,slate)
    for j in range(2):
        rect(817+j*105,31,105,5,ink if j==0 else slate)
    for i,t in enumerate(("0","5","10 m")):
        text(817+i*105,15,t,10,ink,False,True)
    text(1010,795,"北",13,ink,True,True)
    line((1010,753),(1010,787),ink,2)
    line((1003,771),(1010,787),ink,2)
    line((1017,771),(1010,787),ink,2)
    c.showPage()
    c.save()


if __name__=="__main__":
    draw(Path(sys.argv[1]).resolve())
