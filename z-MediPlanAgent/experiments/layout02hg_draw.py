"""Monochrome measured sheets. No solver, no source raster and no diagnostic overlays."""
from math import hypot
from pathlib import Path
import sys

from shapely import Point,box,LineString,union_all,maximum_inscribed_circle
from shapely.geometry import shape
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from experiments.layout02hb_draw import W,H,Book,frame
from experiments.layout02hf_audit import ACCEPTANCE,read,save

BLACK = '#080808'
GRAY = '#525252'
RED = '#BC202B'
WHITE = '#FFFFFF'


def paths(g):
    if g.is_empty:
        return
    if hasattr(g,'geoms'):
        for part in g.geoms:
            yield from paths(part)
    elif g.geom_type in ('LineString','LinearRing'):
        yield list(g.coords)


class Drawing(Book):
    def __init__(self,src,dest,edition,title):
        self.src = src
        self.code = edition
        self.title = title
        self.i = 0
        self.record = []
        self.site = read(src/'blind/site.json')
        self.unit = self.site['mm_px']/1000
        self.shell = shape(self.site['shell'])
        self.spaces = {s['id']:s for s in read(src/'blind/brief.json')['instances']}
        for font,file in [('R','msyh'),('B','msyhbd')]:
            pdfmetrics.registerFont(TTFont(font,str(Path('C:/Windows/Fonts')/(file+'.ttc'))))
        self.c = canvas.Canvas(str(dest/f'Layout02H-{edition}平面效果图册.pdf'),pagesize=(W,H),pageCompression=1)
        self.c.setTitle(title+'   |   一层平面')
        self.c.setAuthor('MediPlan   /   Layout')

    def draw_lines(self,geom,pen,col=BLACK,dash=None):
        c = self.c
        c.saveState()
        c.setLineWidth(pen)
        c.setStrokeColor(HexColor(col))
        c.setLineJoin(1)
        if dash:
            c.setDash(dash)
        path = c.beginPath()
        for pts in paths(geom):
            for i,t in enumerate(pts):
                x,y = self.xy(t)
                (path.lineTo if i else path.moveTo)(x,H-y)
        c.drawPath(path,stroke=1,fill=0)
        c.restoreState()

    def opening(self,r):
        a,b = [tuple(q/self.unit for q in point) for point in r['segment_m']]
        x,y = self.xy(a)
        u,v = self.xy(b)
        span = hypot(u-x,v-y)
        dx,dy = (u-x)/span,(v-y)/span
        nx,ny = -dy,dx
        outer = r['purpose']=='exterior'
        pen = self.outer if outer else self.inner
        self.line((x,y),(u,v),WHITE,pen+.65)
        jamb = min(3.4,max(1.55,span*.165))
        for px,py in [(x,y),(u,v)]:
            self.line((px-nx*jamb,py-ny*jamb),(px+nx*jamb,py+ny*jamb),BLACK,max(.42,pen*.48))
        # Closed leaf in elevation-free plan symbol. There is no observed hinge side.
        if r['purpose']=='service':
            self.draw_lines(LineString([a,b]),.45,BLACK,[1.25,.85])
        else:
            for sign in [-1,1]:
                shift = jamb*.50*sign
                self.line((x+nx*shift,y+ny*shift),(u+nx*shift,v+ny*shift),BLACK,.32)
        if outer:
            mid = LineString([a,b]).centroid
            if self.shell.contains(Point(mid.x+nx,mid.y+ny)):
                nx,ny = -nx,-ny
            cx,cy = (x+u)*.5,(y+v)*.5
            side = max(4,min(span*.57,7.5))
            tip = (cx+nx*1.7,cy+ny*1.7)
            self.polygon([tip,(cx+2*side*nx+side*dx,cy+2*side*ny+side*dy),
                          (cx+2*side*nx-side*dx,cy+2*side*ny-side*dy)],RED)

    def outfit(self,u):
        if not u['passed']:
            return
        witness = u['witness']
        def draw_rect(rect):
            self.draw_lines(box(*(v/self.unit for v in rect)).boundary,.42,'#525252')
        if u['trial']=='single_row':
            for r in witness:
                draw_rect(r)
        elif 'block' in witness:
            draw_rect(witness['block'])
        else:
            for t in witness.get('items',{}).values():
                draw_rect(t)
            if 'basin' in witness.get('zones',{}):
                draw_rect(witness['zones']['basin'])

    def labels(self,key,g,detail):
        area = g.intersection(self.clip_geo)
        if area.is_empty or area.area<.42*g.area:
            return
        name = self.spaces[key]['name']
        urec = self.usage[key]
        if urec['passed']:
            items = urec['witness']
            if urec['trial']=='single_row':
                boxes = items
            elif 'block' in items:
                boxes = [items['block']]
            else:
                boxes = list(items.get('items',{}).values())
                if items.get('zones',{}).get('basin'):
                    boxes.append(items['zones']['basin'])
            occupied = union_all([box(*(q/self.unit for q in t)) for t in boxes])
            if not occupied.is_empty and (area-occupied).area>1:
                area = area-occupied
        center = area.centroid if area.equals(area.envelope) else Point(maximum_inscribed_circle(area,tolerance=.4).coords[0])
        x,y = self.xy(center.coords[0])
        a,b,u,v = area.bounds
        width = min(center.x-a,u-center.x)*2*self.z-1.9
        height = min(center.y-b,v-center.y)*2*self.z-1.7
        if not area.equals(area.envelope):
            clear = center.distance(area.boundary)*self.z*1.77
            width = min(width,clear)
            height = min(height,clear)
        w = max(4,width)
        label = pdfmetrics.stringWidth(name,'R',1)
        target = 10.3 if detail else (7.45 if self.code=='F' else 6.5)
        if self.spaces[key]['level']=='open_space':
            target*=1.18
        size = min(target,w/max(label,2.6),height/2.55)
        if size>=(5.6 if not detail else 6.0):
            self.text(x,y-size*.24,key,size*.9,BLACK,True,'center',w)
            self.text(x,y+size*.99,name,size,BLACK,False,'center',w)
        else:
            size = min(target,w/2.6,height*.85)
            self.text(x,y+size*.36,key,max(3.1,size),BLACK,True,'center',w)
            self.small.append(key)

    def index(self):
        for i,k in enumerate(sorted(self.spaces)):
            col,j = divmod(i,44)
            x = [25,134,956,1065][col]
            y = 85+j*16.12
            self.text(x,y,k,7.8,BLACK,True)
            self.text(x+24,y,self.spaces[k]['name'],7.6,BLACK,False,'left',77)
        for x in [235,946]:
            self.line((x,75),(x,788),'#C3C3C3',.35)

    def strip(self):
        for i,k in enumerate(sorted(self.small)):
            x,y = 32+i%10*113,724+(i//10)*14.4
            self.text(x,y,k,7.5,BLACK,True)
            self.text(x+23,y,self.spaces[k]['name'],7.5,BLACK,limit=86)
        assert len(self.small)<=50

    def page(self,code,alias,region=None,sub='一层平面'):
        c = self.c
        if self.i:
            c.showPage()
        self.i+=1
        self.small=[]
        c.bookmarkPage(str(self.i))
        c.addOutlineEntry(alias+'   /   '+sub,str(self.i))
        self.text(27,39,self.title,17,BLACK,True)
        self.text(W-28,39,sub+'     /     '+alias,14,BLACK,True,'right')
        self.line((27,54),(W-27,54),BLACK,.78)
        self.line((27,798),(W-27,798),BLACK,.58)
        self.text(27,820,'MEDIPLAN     /     02H-'+self.code+'    ·    '+alias,9,BLACK,True)
        self.text(439,820,'门扇按闭合位置示意      ·      虚线表示空间分界      ·      红色三角表示入口',8.4,GRAY)
        self.text(W-28,820,f'{self.i:02}',10,BLACK,True,'right')
        plan=read(self.src/code/'floor.json')
        cells={k:shape(v) for k,v in plan['rooms_px'].items()}
        assert set(cells)==set(self.spaces)
        use=read(self.src/code/'usage.json')
        self.usage=use
        area = (26,62,W-52,729) if region else (
            (23,61,W-46,651) if self.code=='F' else (238,62,705,729))
        xx,yy,w,h = area
        self.xy,self.z = frame(region or self.shell.bounds,area,16)
        self.clip_geo = box(*(region or self.shell.bounds))
        self.inner = 1.28 if region else .92
        self.outer = 2.65 if region else 1.85
        c.saveState()
        clip = c.beginPath()
        clip.rect(xx,H-yy-h,w,h)
        c.clipPath(clip,stroke=0)
        # Distinguish conceptual spatial boundaries from physical openings.
        marks = []
        for e in plan['relations']:
            if e['kind']=='access' and not any(t['id'] for t in e['witnesses']):
                marks.append(cells[e['source']].boundary & cells[e['target']].boundary)
        virtual = union_all(marks)
        for k in cells:
            self.outfit(use[k])
        edges = union_all([g.boundary for g in cells.values()])
        self.draw_lines(edges-virtual,self.inner)
        self.draw_lines(virtual,.39,GRAY,[2.9,2])
        self.draw_lines(self.shell.boundary,self.outer)
        for s in self.site['structure']:
            self.draw_lines(shape(s).boundary,self.inner)
        for e in plan['relations']:
            for r in e['witnesses']:
                if r['id'] or r['purpose']=='service':
                    self.opening(r)
        for k,g in cells.items():
            self.labels(k,g,region)
        c.restoreState()
        if not region:
            (self.index if self.code=='G' else self.strip)()
        self.record.append(dict(page=self.i,source=code,title=sub,small_labels=self.small,alias=alias,
                                geometry=read(self.src/code/'evaluation.json')['geometry_sha256'],doors=len(plan['doors'])))


def draw(root,src,edition,title,regions):
    b=Drawing(src,root,edition,title)
    rows=read(src/'evaluation.json')
    chosen=read(src/'selection.json')['C']['selected']
    valid=[k for k,r in rows.items() if k!='A' and not r['hard']]
    seen=set()
    for k in [chosen,*valid]:
        if k in seen:
            continue
        same=[j for j in valid if rows[j]['geometry_sha256']==rows[k]['geometry_sha256']]
        seen.update(same)
        alias=' · '.join(same)
        b.page(k,alias)
        if k==chosen:
            for sub,region in regions:
                b.page(k,alias,region,sub)
    b.save()
    save(root/f'plates-{edition}.json',b.record)
    print(edition,b.i,len(seen),max(len(row['small_labels']) for row in b.record))


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    draw(root,ACCEPTANCE/'layout02h-f-20261214','F','哈尔滨医科大学附属第一医院门诊保健大楼',[
        ('西翼与候诊厅',(226,514,1206,1550)),('中央大厅与交通核',(1086,877,2433,2002)),
        ('东翼及急诊门厅',(2150,508,2870,2110))])
    draw(root,root,'G','哈尔滨医科大学附属第四医院门诊外科楼',[
        ('住院入口及北部交通核',(580,450,1900,1105)),('西翼与门诊药局',(121,694,1000,1725)),
        ('医技组团与东翼',(1380,690,2329,1584)),('中央休息厅与儿科门诊',(823,1300,2334,1890)),
        ('门诊大厅与挂号区',(511,1816,1468,2790))])
