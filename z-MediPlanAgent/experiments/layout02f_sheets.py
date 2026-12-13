"""Dimensioned schematic SVG plates. No door swing is inferred."""
from argparse import ArgumentParser
from html import escape
from math import ceil, dist
from pathlib import Path

from shapely import box, LineString, union_all, get_parts
from experiments.layout02f import NAMES
from experiments.layout02f_run import F, read, save
from experiments.layout_scale_metrics import shape

INK, TEAL, RED = "#132f3e", "#116b69", "#c32931"
ZONES = {"门诊":"#d8ebef","医技":"#dfdff3","候诊":"#f8e6b9","公共服务":"#f7d4b4",
         "支持":"#dce9db","主交通":"#efd393","工作廊":"#b6d6ca","科内廊":"#f4ebda","入口":"#fac5be"}
FLOW = {"patient":("患者","#b96909"),"staff":("医护","#13639e"),"clean_supply":("洁物","#128266"),
        "soiled_material":("污物","#974182")}


def zone(r,hubs):
    t,g,k = r["type"],r["group_id"],r["id"]
    if t=="corridor":
        if k in hubs:
            return "主交通" if k==hubs[0] else "工作廊"
        return "科内廊"
    if t=="entrance":
        return "入口"
    if t=="hall":
        return "候诊"
    if t in ("registration","pharmacy_counter","service","triage","education","toilet"):
        return "公共服务"
    if t in ("imaging","laboratory","examination") or g in ("technical","imaging"):
        return "医技"
    if t in ("consultation","treatment","nurse_station","observation"):
        return "门诊"
    return "支持"


def text(x,y,s,size=26,color=INK,anchor="start",weight=400,attrs=""):
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:.2f}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}" {attrs}>{escape(str(s))}</text>')


def rect(x,y,w,h,fill):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'


def label_parts(name,room_width):
    if len(name)<=room_width:
        return [name]
    cut = ceil(len(name)/ceil(len(name)/room_width))
    return [name[i:i+cut] for i in range(0,len(name),cut)]


def sheet(folder,detail=False):
    rec,plan,audit,land,use = [read(folder/(k+".json")) for k in ("result","floor_layout","audit","land","usage")]
    n,mode = rec["n"],rec["strategy"]
    title = NAMES.get(mode,mode+" 历史对照")
    subtitle = {"site":"可建范围敏感性 "+folder.name,"pilot":"组织探索","main":"独立复验",
                "control":"存档重测","repeat":"同种子重播"}[rec["phase"]]
    site = shape(plan["site"]["boundary"])
    polys = {r["id"]:shape(r) for r in plan["spaces"]}
    footprint = union_all(list(polys.values()))
    info = {r["id"]:r for r in audit["spaces"]}
    stage = {17:150,21:225,23:160,63:325,154:575}[n]
    subject = site
    if detail:
        if detail in ("north","south"):
            a,b,u,v = footprint.bounds
            cut = (b+v)/2
            subject = box(a,cut-3,u,v) if detail=="north" else box(a,b,u,cut+3)
            title += "   /   上半区放大" if detail=="north" else "   /   下半区放大"
        elif n==154 and detail=="zoom":
            subject = footprint
            title += "   /   建筑放大"
        else:
            subject = union_all([polys[k] for k,v in info.items() if v["group_id"]=="clinic01"])
            title += "   /   内科试排"
        a,b,u,v = subject.bounds
        stage = ceil(max((u-a+1)/.315,(v-b+1)/.202)/5)*5
    scale = 10000/stage
    center = subject.envelope.centroid
    def xy(pt):
        return (1765+(pt[0]-center.x)*scale,1450-(pt[1]-center.y)*scale)
    def points(seq):
        return " ".join("%.2f,%.2f"%xy(p) for p in seq)
    def line(seq,col,w=3,extra=""):
        return f'<polyline points="{points(seq)}" fill="none" stroke="{col}" stroke-width="{w}" {extra}/>'
    def fill(poly,col,stroke=INK,w=3,extra=""):
        rings = [g for p in get_parts(poly) for g in [p.exterior,*p.interiors]]
        path = " ".join("M"+points(g.coords)+"Z" for g in rings)
        return (f'<path d="{path}" fill-rule="evenodd" fill="{col}" stroke="{stroke}" '
                f'stroke-width="{w}" {extra}/>')
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 4200 2970" '
           'font-family="Microsoft YaHei, sans-serif">',rect(0,0,4200,2970,"white"),
           rect(95,88,15,162,TEAL),text(155,142,"MEDIPLAN    /    LAYOUT 02F                                          "+subtitle,
                                      32,TEAL,weight=700),
           text(150,238,f"{n} 实例    {title}",66,weight=700),
           text(4070,146,("人工压力场景" if n>21 else "正式拓扑存档")+"   /   单层研究方案",32,INK,"end"),
           text(4070,228,f"A3   ·   1∶{stage}     /     m、m²      /      "+(f"种子 {rec['seed']}" if "seed" in rec else mode),
                34,TEAL,"end"),rect(95,300,4010,3,INK),
           '<defs><clipPath id="map"><rect x="60" y="328" width="3410" height="2240"/></clipPath></defs>',
           '<g clip-path="url(#map)">']
    if not detail:
        out.append(fill(site,"#f4f5f3","#667579",4))
        for area in plan["site"]["buildable_areas"]:
            out.append(fill(shape(area),"#fff","#7a9d95",3,'stroke-dasharray="22 11"'))
    for g in land["parts"]["court"]:
        r = box(*g["bounds"])
        x,y = xy(r.centroid.coords[0])
        out += [fill(r,"#e2edcd","none"),text(x,y-4,"采光庭",24,TEAL,"middle"),
                text(x,y+30,f'{r.area:.1f}',23,TEAL,"middle")]
    show = set(polys) if detail!="clinic" else {k for k,v in info.items() if v["group_id"]=="clinic01"}
    for k in sorted(show):
        out.append(fill(polys[k],ZONES[zone(info[k],rec["hubs"])],INK,3.5))
    out.append(fill(union_all([polys[k] for k in sorted(show)]),"none",INK,6))
    if detail=="clinic":
        for k in sorted(show):
            r = use["rooms"][k]
            wit = r["witness"] or {}
            for name,area in wit.get("zones",{}).items():
                color = "#fcfaf0" if name in ("link","lane") else "#b8d1db"
                out.append(fill(box(*area),color,"#4b7e8b",2,'stroke-dasharray="10 6"'))
            for area in wit.get("items",{}).values():
                out.append(fill(box(*area),"#fcfcfa",TEAL,3))
            if "block" in wit:
                out.append(fill(box(*wit["block"]),"#bdd3b9","#508567",2,'stroke-dasharray="10 6"'))
            for s in wit.get("seats",[]):
                out.append(fill(box(*s),"#fdf2d6","#8a7325",2))
    external = []
    for door in audit["openings"]:
        a,b = door["segment_m"]
        if {door["from_id"],door["to_id"]}.isdisjoint(show):
            continue
        out.append(line([a,b],"white",10,f'data-door="{door["id"]}"'))
        out.append(line([a,b],"#99b4bb",1.3))
        for x,y in map(xy,(a,b)):
            out.append(f'<circle cx="{x}" cy="{y}" r="2.7" fill="{INK}"/>')
        if door["to_id"] is None:
            external.append(door)
            if not detail:
                out.append(line(door["approach"]["points_m"],RED,4,'stroke-dasharray="13 8"'))
                x,y = xy(door["approach"]["anchor_m"])
                out.append(f'<circle cx="{x}" cy="{y}" r="8" fill="white" stroke="{RED}" stroke-width="4"/>')
    chosen = {}
    for kind,(_,color) in FLOW.items():
        paths = [q for q in audit["circulation"] if q["kind"]==kind]
        if not paths:
            continue
        flow = max(paths,key=lambda q:q["length_m"])
        chosen[kind] = flow["flow_id"]
        if detail=="clinic":
            continue
        for part in flow["parts"]:
            if len(part["points_m"])>1:
                out.append(line(part["points_m"],color,4.5,'stroke-dasharray="11 6" opacity=".85"'))
    for k in sorted(show):
        r,poly = info[k],polys[k]
        name = r["name"]
        pt = r["label_point_m"]
        x,y = xy(pt)
        a,b,u,v = poly.bounds
        wide,high = (u-a)*scale,(v-b)*scale
        if not poly.equals(poly.envelope):
            lengths = []
            for dx,dy in [(1,0),(0,1)]:
                cut = LineString([(pt[0]+t*dx,pt[1]+t*dy) for t in (-500,500)])
                lengths.append(max(p.length for p in get_parts(cut & poly) if p.distance(
                    LineString([pt,pt]))<1e-6)*scale)
            wide,high = lengths
        vertical = high>wide*1.5
        if vertical:
            wide,high = high,wide
        target = 36 if n<=23 or detail=="clinic" else 27 if n<=63 or detail else 21
        names = label_parts(name,max(4, int((wide-6)/target)))
        size = min(target,(wide-6)/max(3.1,*map(len,names)),(high-5)/(1.15*(len(names)+1)))
        area = f'{r["area_m2"]:.1f}'
        if r["type"]=="corridor" and high<68:
            names = [name+"  "+area]
            size = min(target,(wide-8)/len(names[0]),high*.56)
            area = None
        out.append(f'<g data-space="{k}" transform="translate({x:.2f},{y:.2f}) rotate({-90 if vertical else 0})" '
                   'paint-order="stroke" stroke="#fff" stroke-width="2.2" stroke-opacity=".68">')
        lines = [*names,area] if area else names
        for i,item in enumerate(lines):
            yy = (i-(len(lines)-1)/2)*size*1.14+size*.34
            out.append(text(0,yy,item,size if item!=area else size*.91,INK,"middle",550))
        out.append("</g>")
    for i,o in enumerate(external,1):
        k = o["from_id"]
        x,y = xy(o["midpoint_m"])
        cx,cy = xy(polys[k].centroid.coords[0])
        dx,dy = (x-cx,y-cy)
        length = dist((x,y),(cx,cy))
        dx,dy = dx/length,dy/length
        vertices = [(x,y)]+[(x+dx*43+t*dy,y+dy*43-t*dx) for t in (-22,22)]
        out.append('<polygon data-entry="'+k+'" fill="'+RED+'" points="'+" ".join("%.2f,%.2f"%z for z in vertices)+'"/>')
        out.append(text(x+dx*31,y+dy*31+7,i,19,"white","middle",700))
    out.append("</g>")
    out += [rect(3500,350,600,2210,"#f2f6f5"),text(3540,425,"01    面积与交通",34,TEAL,weight=700)]
    m = rec["metrics"]
    values = [("占用净面积",m["occupied_m2"]),("走廊",m["corridor_m2"]),("围合采光庭",land["areas"]["court"]),
              ("封闭无效",land["areas"]["void"]+land["areas"]["thin_internal"]),
              ("患者室内均程",m["flows"]["patient"]["mean_m"])]
    for i,(name,value) in enumerate(values):
        out += [text(3540,502+i*66,name,29),text(4060,502+i*66,f"{value:.1f}",31,INK,"end",650)]
    out.append(text(3540,890,"02    真实外门",34,TEAL,weight=700))
    all_ext = [v for v in audit["openings"] if v["to_id"] is None]
    for i,o in enumerate(all_ext):
        y = 975+215*i
        k = o["from_id"]
        x,v = o["midpoint_m"]
        out += [text(3540,y,f"{i+1}    {info[k]['name']}",31,RED,weight=650),
                text(3540,y+52,k,24),text(3540,y+100,f"中点   {x:.3f} , {v:.3f}",25),
                text(3540,y+146,f"宽 {o['width_m']:.2f}     接近 {o['approach']['length_m']:.1f}",25)]
    out.append(text(3540,1685,"03    本图核查",34,TEAL,weight=700))
    for i,t in enumerate([f"几何    02A    {audit['status']}",f"直通    {m['approved_access_realized']} / {m['approved_access_total']}",
                         f"实门    {len(audit['openings'])} 处",f"分级试排    {sum(use['passed'].values())} / {sum(use['tested'].values())}",
                         "缺项详见使用性清单"]):
        out.append(text(3540,1762+60*i,t,28))
    if detail=="clinic":
        notes = ["白色实线    床、桌、椅","浅蓝虚线    活动区","浅绿虚线    功能块","浅黄小格    试排座位"]
        out.extend(text(3540,2140+i*70,v,28,TEAL) for i,v in enumerate(notes))
    else:
        for i,(kind,ident) in enumerate(chosen.items()):
            label,col = FLOW[kind]
            out += [rect(3540,2125+73*i,65,6,col),text(3640,2136+73*i,label+"   "+ident,27,col)]
    out += [rect(95,2610,4010,3,INK)]
    for i,(k,col) in enumerate(ZONES.items()):
        out += [rect(100+i*328,2670,60,34,col),text(176+i*328,2697,k,29)]
    step = 5 if stage>310 else 2 if stage>126 else 1
    for i in range(4):
        at = 3310+i*step*scale
        out += [rect(at,2683,step*scale,14,INK if i%2==0 else "#8aa7a5"),text(at,2670,step*i,22)]
    out.append(text(3310+4*step*scale,2670,str(4*step)+" m",23))
    note = "实线为场地，绿虚线为可建范围。白色断口为实门，红三角尖端为外门中点，红虚线为接近路径。门扇方向待核。"
    if detail:
        note = "局部放大，右侧指标对应全楼。白色断口为实门。门扇方向、净空及设备接入待核。完整场地和接近路径见同方案总图。"
    out.append(text(100,2820,note,28))
    out.append(text(4080,2820,"示意研究   /   非施工图    ·    Y ↑",28,TEAL,"end",600))
    out.append("</svg>")
    return "".join(out)


def atlas(root):
    index = []
    for path in sorted(root.glob("*/*/*/*/result.json")):
        rec = read(path)
        if rec.get("audit")!="passed":
            continue
        folder = path.parent
        kinds = [False]
        if rec["phase"]=="pilot":
            if rec["n"]==154:
                kinds.extend(["zoom","north","south"])
            if (rec["n"],rec["strategy"]) in [(23,"court"),(63,"street"),(154,"cross")]:
                kinds.append("clinic")
        for detail in kinds:
            file = folder/((detail or "plan")+".svg")
            content = sheet(folder,detail)
            if not file.exists() or content!=file.read_text(encoding="utf-8"):
                file.write_text(content,encoding="utf-8")
            index.append(dict(file=file.relative_to(root).as_posix(),n=rec["n"],mode=rec["strategy"],
                              phase=rec["phase"],kind=detail or "plan",sha=rec["geometry_hash"]))
    save(root/"sheets.json",index)
    print("A3",len(index))


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",nargs="?",type=Path,default=F)
    atlas(parser.parse_args().root)
