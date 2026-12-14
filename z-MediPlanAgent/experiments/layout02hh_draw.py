"""A3 floor sheets, read directly from reviewed coordinates."""
from pathlib import Path
import sys
from shapely import box,union_all,LineString
from shapely.geometry import shape
from experiments.layout02hf_audit import ACCEPTANCE,read,save
from experiments.layout02hg_draw import Drawing,W,H,frame,BLACK,GRAY,WHITE


class Sheets(Drawing):
    def labels(self,key,g,detail):
        # Retain the full ID along the long axis of narrow rectangular spaces.
        x,y,u,v=g.bounds
        w,h=(u-x)*self.z,(v-y)*self.z
        if (not self.usage[key]['passed'] and self.clip_geo.covers(g)
                and g.equals(g.envelope) and h>2*w and w<24 and h>21):
            cx,cy=self.xy(((x+u)/2,(y+v)/2))
            self.c.saveState()
            self.c.translate(cx,H-cy)
            self.c.rotate(90)
            self.c.translate(-50,-50)
            size=min(8.8 if detail else 6.5,w*.53)
            self.text(50,H-50+size*.32,key,size,BLACK,True,'center',h-4)
            self.c.restoreState()
            self.small.append(key)
        else:
            super().labels(key,g,detail)

    def opening(self,w):
        if w['purpose']=='open_passage':
            pts=[tuple(q/self.unit for q in pt) for pt in w['segment_m']]
            self.draw_lines(LineString(pts),self.inner+.6,WHITE)
        else:
            super().opening(w)

    def sheet(self,key,alias,section=None,title='一层平面'):
        plan=read(self.src/key/'floor.json')
        cells={k:shape(t) for k,t in (plan['rooms_px']|plan['landscape_px']).items()}
        self.usage=read(self.src/key/'usage.json')
        for k,v in plan['landscape_px'].items():
            self.spaces[k]=dict(name=v['name'],level='landscape')
            self.usage[k]=dict(passed=None)
        assert set(self.spaces)==set(cells)
        self.small=[]
        c=self.c
        if self.i:
            c.showPage()
        self.i+=1
        c.bookmarkPage(str(self.i))
        c.addOutlineEntry(alias+'　'+title,str(self.i))
        self.text(27,38,self.title,17,BLACK,True)
        self.text(W-28,38,title+'     /     '+alias,14,BLACK,True,'right')
        self.line((27,53),(W-27,53),BLACK,.8)
        self.line((27,798),(W-27,798),BLACK,.6)
        self.text(27,820,'MEDIPLAN     /     02H-H     ·     '+alias,9,BLACK,True)
        self.text(415,820,'门扇按闭合位置示意      ·      虚线表示空间分界      ·      红色三角表示入口',8.5,GRAY)
        self.text(W-28,820,f'{self.i:02}',10,BLACK,True,'right')
        region=section or self.shell.bounds
        area=(23,63,W-46,722) if section else (139,60,W-278,731)
        self.xy,self.z=frame(region,area,16)
        self.clip_geo=box(*region)
        self.inner,self.outer=(1.2,2.6) if section else (.87,1.85)
        c.saveState()
        clip=c.beginPath()
        l,t,w,h=area
        clip.rect(l,H-t-h,w,h)
        c.clipPath(clip,stroke=0)
        marks=[]
        for r in plan['relations']:
            if r['kind']=='access' and not any(v['id'] for v in r['witnesses']):
                marks.append(cells[r['source']].boundary & cells[r['target']].boundary)
        virtual=union_all(marks)
        for k in cells:
            self.outfit(self.usage[k])
        lines=union_all([v.boundary for v in cells.values()])
        self.draw_lines(lines-virtual,self.inner)
        self.draw_lines(virtual,.43,GRAY,[2.8,2])
        self.draw_lines(self.shell.boundary,self.outer)
        for r in plan['relations']:
            for v in r['witnesses']:
                if v['id'] or v['purpose']=='service':
                    self.opening(v)
        for k,g in cells.items():
            self.labels(k,g,section)
        c.restoreState()
        if not section:
            rows=(len(self.small)+1)//2
            for i,k in enumerate(sorted(self.small)):
                x=24 if i<rows else W-135
                y=86+(i%rows)*min(16,690/max(1,rows-1))
                self.text(x,y,k,7.4,BLACK,True)
                self.text(x+25,y,self.spaces[k]['name'],7.6,BLACK,limit=84)
            for x in (139,W-139):
                self.line((x,75),(x,785),'#C3C3C3',.35)
        self.record.append(dict(page=self.i,source=key,alias=alias,section=section,title=title,
                                geometry=read(self.src/key/'evaluation.json')['geometry_sha256'],
                                small=self.small,leaves=sum(w['purpose']=='door' for w in plan['doors']),
                                entrances=sum(w['purpose']=='exterior' for w in plan['doors'])))


def draw(root):
    scores=read(root/'evaluation.json')
    chosen=read(root/'selection.json')['C']['selected']
    book=Sheets(root,root,'H','天津市中心妇产科医院迁址新建工程')
    sections=[('门诊西段与绿化庭院',(1030,330,2010,1060)),
              ('门诊东段与医院街',(1980,330,2820,1050)),
              ('药房与门诊大厅',(1020,944,2210,1626)),
              ('放射科与住院入口',(120,1550,1360,2160)),
              ('急诊与门厅',(1150,1540,1960,2150))]
    eligible=[k for k,v in scores.items() if not v['reference'] and not v['hard']]
    seen=set()
    for k in [chosen,*eligible]:
        if k in seen or k not in eligible:
            continue
        same=[j for j in eligible if scores[j]['geometry_sha256']==scores[k]['geometry_sha256']]
        seen.update(same)
        label=' · '.join(same)
        book.sheet(k,label)
        if k==chosen:
            for name,region in sections:
                book.sheet(k,label,region,name)
    book.save()
    save(root/'sheets.json',book.record)
    print(book.i,max(len(t['small']) for t in book.record))


if __name__=='__main__':
    draw(ACCEPTANCE/sys.argv[1])
