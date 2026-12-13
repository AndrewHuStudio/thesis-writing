"""A3 drawing primitives. Read actual exported polygons, open segments and test footprints."""
from math import hypot
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from shapely import Point, Polygon, box, get_parts, maximum_inscribed_circle, union_all
from shapely.affinity import scale
from shapely.geometry import shape
from experiments.layout02hb_run import BASE,read

W,H=1191,842
INK='#183044'
TEAL='#006E68'
RED='#BF382D'
MUTED='#4D6675'
RULE='#C4D3D6'
WHITE='#FFFFFF'
PAPER='#F3F6F5'
LEGEND={'候诊':'#FBE1AB','公共通道':'#FBF1D9','工作通道':'#9CCDC5','诊疗':'#C4E1F3','医技':'#D9D0ED',
        '辅助':'#E4E9ED','入口':'#F3B3A4','庭院':'#D9EACD','核心':'#ABA4BC','未分配':'#F3F4F0'}
ENTRY='H5-bay-door'
SMALL='H4-23-1-door'
MID='H4-63-1'
LARGE='H4-154-0'


class Book:
    def __init__(self,root,edition='02H-B',title='真实轮廓下的门诊空间与使用检验'):
        self.root=root
        self.edition=edition
        self.v=read(root/'verification.json')
        for font,file in [('R','msyh'),('B','msyhbd')]:
            pdfmetrics.registerFont(TTFont(font,str(Path('C:/Windows/Fonts')/(file+'.ttc'))))
        self.c=canvas.Canvas(str(root/f'Layout{edition}.pdf'),pagesize=(W,H),pageCompression=1)
        self.c.setTitle(f'MediPlan {edition} | {title}')
        self.c.setAuthor('MediPlan · Layout')
        self.i=0

    def text(self,x,y,s,size=12,col=INK,bold=False,align='left',limit=None):
        f='B' if bold else 'R'
        s=str(s)
        width=pdfmetrics.stringWidth(s,f,size)
        if limit and width>limit:
            size*=limit/width
            width=limit
        if align=='center':
            x-=width/2
        if align=='right':
            x-=width
        assert x>=-1 and x+width<=W+1 and y<=H,(s,x,y,width)
        self.c.setFillColor(HexColor(col))
        self.c.setFont(f,size)
        self.c.drawString(x,H-y,s)

    def line(self,p,q,col=RULE,width=1):
        self.c.setLineWidth(width)
        self.c.setStrokeColor(HexColor(col))
        self.c.line(p[0],H-p[1],q[0],H-q[1])

    def rect(self,x,y,w,h,col):
        self.c.setFillColor(HexColor(col))
        self.c.rect(x,H-y-h,w,h,stroke=0,fill=1)

    def polygon(self,pts,fill,stroke=None,width=.6,opacity=1):
        c=self.c
        c.saveState()
        obj=c.beginPath()
        for i,(x,y) in enumerate(pts):
            (obj.lineTo if i else obj.moveTo)(x,H-y)
        obj.close()
        c.setLineWidth(width)
        if stroke:
            c.setStrokeColor(HexColor(stroke))
        if fill:
            c.setFillColor(HexColor(fill))
            c.setFillAlpha(opacity)
        c.drawPath(obj,stroke=int(bool(stroke)),fill=int(bool(fill)))
        c.restoreState()

    def page(self,tag,title,desc):
        if self.i:
            self.c.showPage()
        self.i+=1
        self.c.bookmarkPage(str(self.i))
        self.c.addOutlineEntry(title,str(self.i))
        self.text(38,34,'MEDIPLAN     /     LAYOUT     '+self.edition,11,TEAL,True)
        self.text(299,34,tag,11,MUTED)
        self.text(1150,34,'2026.12.13       /       %02d'%self.i,11,TEAL,True,'right')
        self.line((38,47),(1152,47),TEAL,1.3)
        self.text(37,85,title,25,INK,True,limit=1110)
        self.text(39,111,desc,12,MUTED,limit=1108)
        self.line((38,786),(1152,786))
        for i,(s,col) in enumerate(LEGEND.items()):
            x=39+i*87
            self.rect(x,802,16,10,col)
            self.text(x+21,812,s,10)
        self.text(1151,812,'红三角指向外门   /   离线试验，非施工图',10,RED,False,'right')

    def note(self,x,y,head,lines,w=327,col=TEAL):
        self.text(x,y,head,15,col,True,limit=w)
        for j,s in enumerate(lines):
            self.text(x,y+25+j*20,s,12,INK,limit=w)

    def source(self,key,rect,overlay=False):
        row=read(BASE/f'boundary/{key}.json')
        w,h=row['pixels']
        x,y,r,t=rect
        s=min(r/w,t/h)
        left=x+(r-w*s)/2
        top=y+(t-h*s)/2
        self.c.drawImage(str(BASE/row['source']),left,H-top-s*h,w*s,h*s,mask='auto')
        if overlay:
            def xy(pt):
                return left+pt[0]*s,top+pt[1]*s
            self.polygon(list(map(xy,row['outer'])),None,RED,1.55)
            for field,col in [('courts',TEAL),('cores','#714BB3'),('uncertain','#CF741D')]:
                for ring in row[field]:
                    self.polygon(list(map(xy,ring)),col,col,1,.23)
            for e in row['entries']:
                self.line(*map(xy,e['span']),'#1F58BF',3)

    def save(self):
        self.c.save()


def frame(bounds,area,pad=16,ratio=None):
    x,y,u,v=bounds
    a,b,w,h=area
    z=ratio or min((w-2*pad)/(u-x),(h-2*pad)/(v-y))
    return lambda pt:(a+w/2+z*(pt[0]-(x+u)/2),b+h/2+z*(pt[1]-(y+v)/2)),z


def room_type(key,t):
    if t=='hall':
        return '候诊'
    if t=='corridor':
        return '工作通道' if 'work' in key else '公共通道'
    if t=='entrance':
        return '入口'
    if t in ('consultation','treatment','nurse_station','observation','medication_preparation'):
        return '诊疗'
    if t in ('examination','imaging','laboratory','pharmacy_counter'):
        return '医技'
    return '辅助'


def metric(g):
    return scale(shape(g),.001,.001,origin=(0,0))


class Drawing:
    def __init__(self,book,name):
        self.book,self.name=book,name
        old=name in ('A','C')
        folder=(BASE if old else book.root)/name
        m=read((BASE/'C' if old else folder)/'mask.json')
        self.shell=metric(m['shell'])
        self.courts=metric(m['court'])
        self.cores=list(map(metric,m['cores']))
        self.review=read((book.root/('prior-'+name) if old else folder)/'review.json')
        self.usage=read(folder/'usage.json')['rooms']
        self.info={s['id']:s for s in read(folder/'audit.json')['spaces']}
        self.routes=read(folder/'routes.json')['segments']
        a,b=m['to_site_mm'][4:]
        self.convert=(lambda p:(p[1]-b/1000,a/1000-p[0])) if m['to_site_mm'][:4]==[0,-1,1,0] else (
            lambda p:(p[0]-a/1000,p[1]-b/1000))
        layout=read(folder/'floor_layout.json')
        self.rooms={s['id']:Polygon(list(map(self.convert,s['polygon']['exterior']))) for s in layout['spaces']}
        self.doors=[dict(o,segment=list(map(self.convert,o['segment']))) for o in layout['openings']]
        self.bounds=self.shell.bounds if name!='A' else union_all(list(self.rooms.values())).bounds

    def paint(self,area,bounds=None,trial=False,names=True,paths=False,focus=(),ratio=None):
        b=self.book
        bounds=bounds or self.bounds
        xy,z=frame(bounds,area,16,ratio)
        x,y,w,h=area
        b.c.saveState()
        clip=b.c.beginPath()
        clip.rect(x,H-y-h,w,h)
        b.c.clipPath(clip,stroke=0)
        def poly(g,color,border=INK,lw=.55):
            b.polygon(list(map(xy,g.exterior.coords)),color,border,lw)
        if self.name!='A':
            poly(self.shell,LEGEND['未分配'],INK,1.6)
            for g in get_parts(self.courts):
                poly(g,LEGEND['庭院'],TEAL,1.2)
                p=xy(g.centroid.coords[0])
                if names and (g.bounds[2]-g.bounds[0])*z>40:
                    b.text(p[0],p[1]+3,'庭院',10,TEAL,True,'center')
            for g in self.cores:
                poly(g,LEGEND['核心'],MUTED)
        for k,g in self.rooms.items():
            poly(g,LEGEND[room_type(k,self.info[k]['type'])],INK,min(1.1,z*.055))
        if trial:
            for k,r in self.usage.items():
                rec=r['witness'] or {}
                if trial=='extra' and k in self.review['waiting']:
                    rec=self.review['waiting'][k]['extra'] or {}
                def item(rect,c,rot=False):
                    rect=box(*rect)
                    g=rect if rot else Polygon(list(map(self.convert,rect.exterior.coords)))
                    poly(g,c,TEAL,.42)
                for s in rec.get('seats',[]):
                    item(s,'#417F74')
                for s in rec.get('stands',[]):
                    u,v=xy(self.convert(s))
                    b.rect(u-1.6,v-1.6,3.2,3.2,RED)
                for s in rec.get('zones',{}).values():
                    item(s,'#E3F0F2')
                for s in rec.get('items',{}).values():
                    item(s,'#779DAF')
                if rec.get('block'):
                    item(rec['block'],'#B3C9C9')
                if rec.get('turn_center'):
                    u,v=xy(self.convert(rec['turn_center']))
                    b.c.setStrokeColor(HexColor(TEAL))
                    b.c.setLineWidth(.75)
                    b.c.circle(u,H-v,.75*z,stroke=1)
                fit=self.review['rotation_fits'].get(k)
                if fit:
                    for v,col in [('lane',WHITE),('bed','#83A7BD'),('desk','#83A7BD'),
                                  ('basin',TEAL),('washing','#B8D9CF')]:
                        item(fit[v],col,True)
        if paths:
            for leg in self.routes:
                pts=[xy(self.convert(q)) for q in leg['points']]
                for start,end in zip(pts,pts[1:]):
                    b.line(start,end,{'patient':'#B17610','staff':'#086B80'}.get(leg['kind'],'#8156A3'),.75)
        if names:
            for k,g in self.rooms.items():
                r=self.info[k]
                if r['type']=='corridor' and (len(self.rooms)>23 or paths):
                    continue
                pt=maximum_inscribed_circle(g,tolerance=.03).coords[0] if not g.equals(g.envelope) else g.centroid.coords[0]
                u,v=xy(pt)
                if not (x+7<u<x+w-7 and y+7<v<y+h-7):
                    continue
                title=r['name'].replace('护士工作站','护士站').replace('入口服务交通区','到达').replace(
                    '受控工作通道','工作').replace('患者分流通道','患者').replace('科内走廊','走廊')
                if r['name'] in ['普通诊室','处置室','采样室']:
                    title+=k[-1]
                if len(self.rooms)>23:
                    for part in ['内科','外科','儿科','全科','妇科','皮肤科','耳鼻喉科','眼科','门诊检验','门诊']:
                        title=title.replace(part,'')
                    title=title.replace('专科检查室','检查').replace('污物暂存','污物').replace('药品准备室','准备')
                if not title:
                    title=r['name'][:2]
                cap=2*g.boundary.distance(Point(pt))*z
                span=(g.bounds[2]-g.bounds[0])*z if g.equals(g.envelope) else cap
                fs=min(11,cap*.48,(span-6)/len(title))
                if fs<4:
                    title=title[:2]
                    fs=min(7,cap*.48,(span-5)/len(title))
                if fs>=3.4 and x+fs*len(title)/2<u<x+w-fs*len(title)/2:
                    b.text(u,v+fs*.34,title,fs,INK,False,'center')
        for door in self.doors:
            p,q=map(xy,door['segment'])
            dx,dy=q[0]-p[0],q[1]-p[1]
            length=hypot(dx,dy)
            nx,ny=-dy/length,dx/length
            cx,cy=(p[0]+q[0])/2,(p[1]+q[1])/2
            b.line(p,q,WHITE,3.1)
            for i,j in [p,q]:
                b.line((i-1.7*nx,j-1.7*ny),(i+1.7*nx,j+1.7*ny),INK,.65)
            if door['id'] in focus:
                b.line((cx-4*nx,cy-4*ny),(cx+4*nx,cy+4*ny),RED,1.7)
                b.c.setStrokeColor(HexColor(RED))
                b.c.setLineWidth(1.35)
                b.c.circle(cx,H-cy,length*.56,stroke=1)
            if not door['to_id']:
                g=self.rooms[door['from_id']]
                u,v=xy(g.representative_point().coords[0])
                if nx*(u-cx)+ny*(v-cy)>0:
                    nx,ny=-nx,-ny
                size=min(11,max(6,z*.64))
                b.polygon([(cx+nx*2,cy+ny*2),
                           (cx+nx*(size+2)+ny*size*.58,cy+ny*(size+2)-nx*size*.58),
                           (cx+nx*(size+2)-ny*size*.58,cy+ny*(size+2)+nx*size*.58)],RED)
        b.c.restoreState()
        return xy,z
