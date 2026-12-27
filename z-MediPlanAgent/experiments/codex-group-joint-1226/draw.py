"""Draw only the measured axes, opening widths and retained columns of each case."""
from functools import lru_cache
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).parent
N = 3
INK = "#172F42"
GREY = "#53697B"
PUBLIC = "#D9E9F6"
STAFF = "#C9E9DD"
WAIT = "#FFDF9B"
CLINIC = "#F4F6F8"
RED = "#DA573B"
WALK = "#04755E"
BLUE = "#125FA3"
SCALE = 21


@lru_cache(None)
def font(n,bold):
    return ImageFont.truetype("C:/Windows/Fonts/msyh"+("bd" if bold else "")+".ttc", N*n)


def label(pen,x,y,value,size=17,color=INK,bold=False,anchor="lm",halo=0):
    pen.text((N*x,N*y),value,font=font(size,bold),anchor=anchor,fill=color,
             stroke_width=halo*N,stroke_fill="white")


def local_panel(record, h, service):
    plan = record["assembled"]["plan"]
    cells = plan["boxes"]
    names = record["sizes"]
    after = bool(plan.get("columns"))
    canvas = Image.new("RGB",(N*784,N*790),"white")
    d = ImageDraw.Draw(canvas)
    members = [k for k in cells if k in names and ("service" in names[k] or k.startswith("local"))]
    x0 = min(cells[k][0] for k in members)-2
    y0 = (min(cells[k][1] for k in members)+max(cells[k][3] for k in members))/2
    def pt(x,y):
        return (round(N*SCALE*(x-x0)),round(N*(395-SCALE*(y-y0))))
    def rect(r):
        return [pt(r[0],r[3]),pt(r[2],r[1])]
    rooms = {}
    for k,r in cells.items():
        style = CLINIC
        if k in h["branches"]+[h["aux"],"east","west","hall"]:
            style = PUBLIC
        if k in [h["work"],"staff_node",*h["leaves"][h["work"]]]:
            style = STAFF
        if k == h["wait"]:
            style = WAIT
        rooms[k] = style
        d.rectangle(rect(r),fill=style)
    for gap in record["assembled"]["enclosure"]["voids"]:
        d.polygon([pt(*p) for p in gap["outline"]], fill="#F7A490")
    for r in cells.values():
        d.rectangle(rect(r),outline=INK,width=2*N)
    for door in plan["doors"]:
        i = 1-door["axis"]
        a,b = [list(door["point"]) for _ in range(2)]
        a[i] -= door["width"]/2
        b[i] += door["width"]/2
        d.line([pt(*a),pt(*b)],fill="white",width=5*N)
        if door["kind"] == "door":
            d.line([pt(*a),pt(*b)],fill="#81909D",width=N)
    for x,y in plan.get("columns",[]):
        d.rectangle(rect([x-.18,y-.18,x+.18,y+.18]),fill=INK)
    names_short = {h["work"]:"工作廊",h["wait"]:"候诊",h["office"]:"医办"}
    for k,r in cells.items():
        if k not in members or k in h["branches"] or k == h["aux"]:
            continue
        text = names_short.get(k,names[k].get("name","").replace(service,""))
        if k in h["clinics"]:
            text = k.split(":")[-1]
        text = text.replace("医护休息","休息").replace("卫生间","卫")
        x,y = pt((r[0]+r[2])/2,(r[1]+r[3])/2)
        if k == h["work"]:
            x = pt(r[2]-1.9,r[1])[0]
        if k == h["office"] and after:
            x += 28*N
        if k == h["wait"] and after:
            x += 61*N
        if k == h["clinics"][0] and after:
            y -= 17*N
        size = 14 if text=="分诊台" else 20 if k==h["wait"] else 16
        label(d,x/N,y/N,text,size,INK,k in (h["wait"],h["office"]),"mm")
    if after:
        for role,color in [("patient",BLUE),("no_wait",WALK)]:
            poly = record["walks"]["clinics"][h["clinics"][0]][role]["polyline"]
            nodes = [pt(*p) for p in poly]
            d.line(nodes,fill="white",width=N*6,joint="curve")
            d.line(nodes,fill=color,width=N*3,joint="curve")
            for p in (nodes[0],nodes[-1]):
                d.ellipse((p[0]-N*4,p[1]-N*4,p[0]+N*4,p[1]+N*4),fill=color)
    else:
        gap, = record["assembled"]["enclosure"]["voids"]
        a,b,c,e = gap["bounds"]
        u,v = pt((a+c)/2,(b+e)/2)
        label(d,u/N,v/N,f"{gap['axis_m2']:.2f}",15,"#832612",True,"mm")
    return canvas


def draw(i):
    def load(key):
        return json.loads((ROOT/f"{key}/{i}.json").read_bytes())
    before,after = load("free"),load("gates4")
    assert all(before[k] == after[k] for k in ("graph","sizes","seed","budget"))
    h = load("shape7")["motif"]
    service = h["feedback"]["service"]
    canvas = Image.new("RGB",(N*1696,N*1096),"white")
    d = ImageDraw.Draw(canvas)
    label(d,52,51,f"{service}   /   193 房任务 · 局部",31,INK,True)
    label(d,1642,49,"同一场地与五入口  ·  组团及相邻干路截取",19,GREY,False,"rm")
    d.line([N*52,N*94,N*1642,N*94],fill="#A5B4C1",width=N)
    for j,rec in enumerate([before,after]):
        x = (52,862)[j]
        label(d,x,136,("干路自由接入","干路对齐与接面定向")[j],23,INK,True)
        gap = rec["summary"]["unassigned"]
        msg = f"未分配 {gap:.2f} m²" if j == 0 else "未分配 0 m²"
        label(d,x+779,136,msg,20,RED if not j else WALK,True,"rm")
        canvas.paste(local_panel(rec,h,service),(x*N,177*N))
    d.line([52*N,978*N,1642*N,978*N],fill="#A5B4C1",width=N)
    for x,kind,color in [(55,"柱",INK),(150,"未分配", "#F7A490"),(293,"候诊至 01",BLUE),(484,"医办至 01",WALK)]:
        d.rectangle([x*N,1022*N,(x+15)*N,1037*N],fill=color)
        label(d,x+26,1030,kind,18,GREY)
    label(d,785,1030,"左图未进入柱网复核，右图绘制实测室内路径。",17,GREY)
    x=1515
    d.line([N*x,N*1030,N*(x+5*SCALE),N*1030],width=N*3,fill=INK)
    for t in (0,5):
        u=x+t*SCALE
        d.line([u*N,1024*N,u*N,1035*N],width=2*N,fill=INK)
        label(d,u,1053,"0" if not t else "5 m",15,INK,False,"mm")
    path = ROOT/f"local-{i}.png"
    canvas.resize((1696,1096),Image.Resampling.LANCZOS).save(path)
    print(i,service,path.name,path.stat().st_size)


if __name__=="__main__":
    for code in (24,25):
        draw(code)
