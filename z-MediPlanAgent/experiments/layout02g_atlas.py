"""A3 vector comparison plates. All coordinates come from the evidence directories."""
from io import BytesIO
from statistics import median
from math import sqrt
import sys

from PIL import Image
import pymupdf as pdf
from shapely import Polygon, box, Point, union_all
from shapely.affinity import scale
from experiments.layout02g_cases import ACCEPTANCE, ROOT, SELECT, read, shape, CLINIC
from experiments.layout02g_verify import geometry
from experiments.layout02f_run import F


def color(s):
    return tuple(v/255 for v in bytes.fromhex(s))


INK=color('193344')
TEAL=color('007369')
GREY=color('5a7180')
LINE=color('cedadb')
RED=color('c12c35')
PALETTE={'候诊及大厅':'ffe1a8','公共交通':'f4ca7b','受控及后勤':'8acbc3','诊疗':'c0dff4',
         '医技':'cbc6e8','辅助及其他':'e3e9eb','庭院':'cee6b7','入口':'f8b69f'}
W,H=1191,842


def use(t,name):
    if t=='hall':
        return '候诊及大厅'
    if t=='corridor':
        return '受控及后勤' if any(a in name for a in ('医护','工作通道','后勤','职員','スタッフ','受控')) else '公共交通'
    if t in ('landscape','courtyard'):
        return '庭院'
    if t in ('entrance','vestibule'):
        return '入口'
    if t in CLINIC or t=='observation':
        return '诊疗'
    if t in ('imaging','laboratory','pharmacy','pharmacy_counter'):
        return '医技'
    return '辅助及其他'


def txt(pg,x,y,s,size=11,c=INK,center=False):
    s=str(s)
    # Built-in CJK glyphs have full em widths in this PDF font.
    if center:
        x-=size*len(s)/2
    pg.insert_text((x,y),s,fontsize=size,fontname='china-s',color=c)


def sheet(doc,title,sub):
    pg=doc.new_page(width=W,height=H)
    txt(pg,35,34,'MEDIPLAN    /    LAYOUT    02G                                  2026.12.13',10,TEAL)
    txt(pg,1100,34,f'{pg.number+1:02d}',11,TEAL)
    pg.draw_line((35,46),(1156,46),color=TEAL,width=1)
    txt(pg,35,82,title,24)
    txt(pg,36,108,sub,11,GREY)
    pg.draw_line((35,783),(1156,783),color=LINE)
    for j,(name,col) in enumerate(PALETTE.items()):
        x=35+124*j
        pg.draw_rect((x,801,x+14,811),color=None,fill=color(col))
        txt(pg,x+21,811,name,9)
    txt(pg,1035,811,'红三角为入口',10,RED)
    return pg


def scene(polys,names,types,doors,**kw):
    return dict(p=polys,names=names,types=types,doors=doors,bounds=union_all(list(polys.values())).bounds,**kw)


def draw(pg,d,area,ratio=None,sign=1,detail=False):
    xx,yy,ww,hh=area
    a,b,c,e=d['bounds']
    z=ratio or min((ww-20)/(c-a),(hh-20)/(e-b))
    def xy(pt):
        return (xx+ww/2+(pt[0]-(a+c)/2)*z, yy+hh/2+sign*(pt[1]-(b+e)/2)*z)
    def poly(p,fill,stroke=INK,width=.55):
        pg.draw_polyline([xy(q) for q in p.exterior.coords],color=stroke,fill=fill,width=width,closePath=True)
    if 'site' in d:
        poly(d['site'],color('f2f5f4'),LINE)
        poly(d['land'],(1,1,1),LINE)
        for p in d['courts']:
            poly(p,color(PALETTE['庭院']),TEAL)
    for k,p in d['p'].items():
        poly(p,color(PALETTE[use(d['types'][k],d['names'][k])]))
    if detail or d.get('blocks'):
        for q in d.get('items',[]):
            poly(box(*q),color('f4f8f9'),GREY,.45)
    for line in d.get('routes',[]):
        pg.draw_polyline([xy(pt) for pt in line],color=RED,width=.65,closePath=False)
    for k,p in d['p'].items():
        pt=p.representative_point()
        name=d['names'][k].split('（')[0][:10]
        w=(p.bounds[2]-p.bounds[0])*z
        h=(p.bounds[3]-p.bounds[1])*z
        if not p.equals(p.envelope):
            w=min(w,2*pt.distance(p.boundary)*z)
        fs=min(11 if detail else 9,(w-3)/max(len(name),1),h*.35)
        if fs<4.6:
            name=k[-3:] if k.startswith('S') else name[:2]
            fs=min(7,(w-1)/max(len(name),1),h*.5)
        if fs>=3.2:
            x,y=xy(pt.coords[0])
            txt(pg,x,y+fs*.32,name,fs,center=True)
            if detail and h>45 and w>46 and p.equals(p.envelope):
                txt(pg,x,y+fs+6,f'{p.area:.1f}㎡',8,GREY,True)
    for door in d['doors']:
        p,q=map(xy,door['segment'])
        pg.draw_line(p,q,color=(1,1,1),width=2.1,lineCap=0)
        if door['b'] is None:
            x,y=(p[0]+q[0])/2,(p[1]+q[1])/2
            pg.draw_polyline([(x,y-4),(x+4,y+3),(x-4,y+3)],fill=RED,color=RED,closePath=True)
    for pt in d.get('ports',[]):
        pg.draw_circle(xy(pt),1,color=TEAL,fill=TEAL,width=.25)
    for pt in d.get('entries',[]):
        x,y=xy(pt)
        pg.draw_polyline([(x,y-4),(x+4,y+3),(x-4,y+3)],fill=RED,color=RED,closePath=True)
    return z


def reference(case,program):
    raw=read(ROOT.parent/case['files']['annotation']['path'])
    allp={s['id']:Polygon(s['polygon_px']) for s in raw['spaces']}
    z=12/sqrt(median(p.area for p in allp.values()))
    p={k:scale(allp[k],z,z,origin=(0,0)) for k in program['types']}
    names={k:case['rooms'][k]['name'] for k in p}
    def point(row):
        return [v*z for v in row['position_px']]
    ports=[point(op) for e in raw['relations'] if e['source'] in p and e['target'] in p
           for op in e.get('openings',[]) if op.get('position_px')]
    return scene(p,names,program['types'],[],ports=ports,
                 entries=[point(e) for e in case['entrances'] if e['target'] in p])


def scale_for(scenes,w,h):
    bounds=[s['bounds'] for s in scenes if s]
    return min(min((w-24)/(c-a),(h-24)/(e-b)) for a,b,c,e in bounds)


def reverse(doc,root,i,case,scope,verified):
    path=root/i/scope
    d=read(path/'program.json')
    comp=read(path/'comparison.json')
    local=scope=='local'
    name=case['project'].split('_')[0]
    title=f'{i}   {name}    /    '+('组团放大   '+d['hub'] if local else '全图反演')
    role='开发' if SELECT[i]=='dev' else '留出'
    sub=f'{role}样本   ·   {len(d["types"])} 个空间   /   {len(d["edges"])} 条复核直通   /   {len(d["entries"])} 处入口'
    sub+=f'   /   {len(d["boundary"])} 条图外接口另存' if local else f'   /   复核图共 {case["components"]} 个连通分量'
    pg=sheet(doc,title,sub)
    ref=reference(case,d)
    win=comp['winner']
    if (path/'fold.json').exists():
        win='fold'
        comp['trials'][win]=read(path/'fold.json')
    scenes=[ref]
    for key in ['B',win]:
        rec=comp['trials'].get(key,{})
        scenes.append(scene(geometry(rec),ref['names'],d['types'],rec['metrics']['doors']) if rec.get('metrics') else None)
    z=scale_for(scenes,362,358)
    for j,s in enumerate(scenes):
        x=34+380*j
        txt(pg,x,153,['A    标注几何','B    02C 归一化基线','C    '+('折厅补试' if win=='fold' else '功能分组与比例引导')][j],14,TEAL)
        pg.draw_line((x,165),(x+360,165),color=LINE)
        if s:
            draw(pg,s,(x,180,362,358),z)
        else:
            status=comp['trials']['B' if j==1 else 'C']['status']
            txt(pg,x+30,345,'受限矩形模型无解' if status=='INFEASIBLE' else '预算内未找到候选',15,GREY)
            txt(pg,x+30,370,status,10,RED)
        if j==0:
            with Image.open(ROOT.parent/case['files']['image']['path']) as im:
                im.thumbnail((950,540))
                out=BytesIO()
                im.convert('RGB').save(out,'JPEG',quality=85)
            pg.insert_image((x,556,x+340,731),stream=out.getvalue())
        elif s:
            m=verified['runs']['B' if j==1 else win]
            for k,t in enumerate([f'直通开口    {m["edges"]}     /     平均面积误差    {m["error"]:.1%}',
                                  f'矩形填充    {m["fill"]:.1%}     /     内孔比    {m["enclosed"]:.1%}',
                                  f'几何分块    {m["parts"]}     /     临床活动块    {m["fit"]} / {m["tested"]}',
                                  '入口可达    '+(f'{m["reachable"]} / {m["n"]}' if m['entries'] else '局部无入口，未评'),
                                  '记录    '+('B' if j==1 else win)]):
                txt(pg,x,583+k*31,t,11,GREY if k>2 else INK)
    txt(pg,35,765,'同页按全图空间面积中位数归一，左下原图独立缩放。青点为原标注开口位置，白段为生成开口。交通属性按名称示意，灰色含未知用途。',10,GREY)


def formal_scene(path,group=None):
    layout=read(path/'floor_layout.json')
    audit=read(path/'audit.json')
    names={r['id']:r['name'] for r in audit['spaces'] if group is None or r['group_id']==group}
    types={r['id']:r['type'] for r in audit['spaces']}
    p={r['id']:shape(r) for r in layout['spaces'] if r['id'] in names}
    doors=[dict(segment=o['segment'],b=o['to_id']) for o in layout['openings']
           if o['from_id'] in p or o['to_id'] in p]
    if group:
        items=[]
        for k,row in read(path/'usage.json')['rooms'].items():
            if k not in p or not row['witness']:
                continue
            w=row['witness']
            items+=list(w.get('items',{}).values())+w.get('seats',[])
            if 'block' in w:
                items.append(w['block'])
        return scene(p,names,types,doors,items=items)
    routes=[o['approach']['points_m'] for o in audit['openings'] if o.get('approach')]
    courts=[box(*v) for v in read(path/'result.json')['reserved']]
    d=scene(p,names,types,doors,site=shape(layout['site']['boundary']),routes=routes,
            land=shape(layout['site']['buildable_areas'][0]),courts=courts)
    d['bounds']=d['site'].bounds
    return d


def pair(doc,root,n,mode,group=None):
    small=n in (17,21)
    name={'end':'双端诊室','street':'单侧医院街','court':'分院采光庭','cross':'横厅分诊'}[mode]
    title=f'{n} 实例    /    {name}'+('    /    '+group if group else '')
    sub='局部放大    房间面积为净多边形面积，白段标实门。白色矩形仅绘已验证的设备、活动块或候诊席位。' if group else '同页同尺度    灰边为退界，红线为室外接近路径。净面积、通行与使用分别核算。'
    pg=sheet(doc,title,sub)
    old=F/str(n)/('control/02E/archive' if small else f'pilot/{mode}/2026')
    new=root/('D' if small else 'D2')/str(n)/mode/'base'
    scenes=[formal_scene(p,group) for p in (old,new)]
    z=scale_for(scenes,550,475)
    m=read(new/'metrics.json')
    ref=next(r for r in read(F/'metrics.json') if r['n']==n and r['mode']==('02E' if small else mode)
             and r['phase']==('control' if small else 'pilot'))
    for j,(s,t) in enumerate(zip(scenes,[ref,m])):
        x=35+j*570
        txt(pg,x,150,('02E    折廊' if small else '02F    原组织') if not j else
            ('02G    双端诊室' if small else '02G    候诊局部退让与后勤位置限制'),14,TEAL)
        draw(pg,s,(x,168,550,475),z,-1,bool(group))
        bar=next(k for k in [20,10,5,2,1] if k*z<180)
        pg.draw_line((x+4,655),(x+4+z*bar,655),color=INK,width=2)
        txt(pg,x+10+z*bar,659,str(bar)+' m',9)
        txt(pg,x,698,f'全案    试排 {t["used"]}/{t["tested"]}    席位 {t["seats"]}    走廊 {t["corridor"]:.1f} ㎡',11)
        txt(pg,x,724,f'患者全程 {t["patient_outside"]:.1f} m     医护全程 {t["staff_outside"]:.1f} m',11)
        txt(pg,x,752,'组合检查通过' if t['passed'] else '组合检查未通过',11,TEAL if t['passed'] else RED)


def appendix(doc,root,cases):
    for i in ['78','89']:
        path=root/i/'full'
        comp=read(path/'comparison.json')
        moved=read(path/'doors.json')
        versions=[('原候选',comp['trials'][comp['winner']],moved['before']),
                  ('只改门位',moved['plan'],moved['after'])]
        if (path/'resize.json').exists():
            size=read(path/'resize.json')
            versions.append(('增加净深条件后再分割',size['plan'],size['after']))
        pg=sheet(doc,i+'    /    开口与活动区的联合检查',
                 '事后诊断    白块占对应房间面积的 36%，仅检查角部摆放与门前空间。图中显示临床房间及共墙开口，其他空间省略。')
        scenes=[]
        for title,plan,m in versions:
            keys=m['blocks']
            p={k:v for k,v in geometry(plan).items() if k in keys}
            names={k:k for k in keys}
            doors=[v for v in plan['metrics']['doors'] if v['a'] in keys or v['b'] in keys]
            scenes.append(scene(p,names,read(path/'program.json')['types'],doors,blocks=True,
                                items=[b for b in keys.values() if b]))
        w=1120/len(scenes)
        z=scale_for(scenes,w-16,420)
        for j,((title,plan,m),d) in enumerate(zip(versions,scenes)):
            x=35+w*j
            txt(pg,x,166,title,15,TEAL)
            draw(pg,d,(x,185,w-16,420),z)
            txt(pg,x,654,f'活动块    {m["fit"]} / {m["tested"]}',13)
            missing=[k for k,b in m['blocks'].items() if not b]
            txt(pg,x,684,'未放下    '+'  '.join(missing) if missing else '本项全部放下',11,RED if missing else TEAL)
        txt(pg,35,752,'78 号的两个独立卫生间仍无入口路径。' if i=='78' else '89 号 S009 连接四个空间。移动一处开口后仍需复核实际通行净宽。',11,GREY)
    for n,mode in [(23,'street'),(63,'street'),(154,'cross')]:
        pg=sheet(doc,str(n)+' 实例    /    可建范围变化',
                 '接驳点、用地边界和正式通行关系固定。白色为本次可建面，红线为场地接近路径。')
        paths=[root/'D2'/str(n)/mode/s for s in ('x75','y85','y65')]
        scenes=[formal_scene(p) if (p/'metrics.json').exists() else None for p in paths]
        z=scale_for(scenes,358,425)
        for j,(s,p) in enumerate(zip(scenes,paths)):
            x=35+j*380
            txt(pg,x,160,['西侧收进至 75%','北侧收进至 85%','北侧收进至 65%'][j],14,TEAL)
            if not s:
                txt(pg,x,385,'枚举范围内未找到落位',14,RED)
                continue
            draw(pg,s,(x,185,358,425),z,-1)
            m=read(p/'metrics.json')
            txt(pg,x,644,f'试排 {m["used"]}/{m["tested"]}    席位 {m["seats"]}',12)
            txt(pg,x,675,f'患者全程 {m["patient_outside"]:.1f} m',12)
            txt(pg,x,706,'组合通过' if m['passed'] else '组合未通过',11,TEAL if m['passed'] else RED)


def atlas(root):
    doc=pdf.open()
    cases=read(root/'cases.json')
    verified=read(root/'verified.json')
    pg=sheet(doc,'门诊平面生成    /    真实案例与开放任务','研究图册     110 张标注平面   ·   12 个反演样本   ·   5 个局部组团   ·   正式交接与人工压力场景')
    hero=formal_scene(root/'D2/154/court/base')
    hero['bounds']=union_all(list(hero['p'].values())).bounds
    for k in ['site','routes']:
        hero.pop(k)
    for p in hero['courts']:
        hero['p'][str(p)]=p
        hero['names'][str(p)]='采光庭'
        hero['types'][str(p)]='courtyard'
    draw(pg,hero,(27,155,750,570),sign=-1)
    for j,(a,b) in enumerate([('01    真实平面反演','先看原图、标注与同输入的两次生成。'),
                               ('02    局部放大','整图无解或超限时，另列局部和图外接口。'),
                               ('03    开放任务','米制图对照门位、家具、候诊与室外接近。'),
                               ('读图边界','无量纲活动块不代表设备与规范核验。')]):
        txt(pg,815,230+j*123,a,15,TEAL)
        txt(pg,815,260+j*123,b,11)
    txt(pg,36,753,'154 实例    分院采光庭   /   人工压力任务，庭院按预留用途表示。图纸供方法比较，未做施工及合规审查。',11,GREY)
    for i in sorted(SELECT,key=int):
        for scope in ['full','local']:
            if i+'-'+scope in verified:
                reverse(doc,root,i,cases[i],scope,verified[i+'-'+scope])
    for n in (17,21,23,63,154):
        for mode in (['end'] if n<23 else ['cross' if n==154 else 'street','court']):
            pair(doc,root,n,mode)
    for n,mode,group in [(23,'street','clinic01'),(63,'street','clinic01'),(63,'court','imaging'),
                         (154,'cross','clinic01'),(154,'court','technical')]:
        pair(doc,root,n,mode,group)
    appendix(doc,root,cases)
    doc.set_toc([[1,'研究图册',1],[1,'反演与组团',2],[1,'开放任务',19],[1,'局部试排',27],[1,'移门与再分割',32],[1,'改变可建范围',34]])
    doc.save(root/'Layout02G.pdf',garbage=4,deflate=True)
    print(len(doc))


if __name__=='__main__':
    atlas(ACCEPTANCE/sys.argv[1])
