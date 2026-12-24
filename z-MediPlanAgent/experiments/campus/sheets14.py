from pathlib import Path
import json,sys,os,sqlite3,base64,datetime,html
import pymupdf as fitz
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor as C
V=Path('workspace/acceptance/14-1224')
RUN=V/'run'
def read(p):return json.loads(p.read_bytes())
def save(p,d):
 with p.open('x',encoding='utf8')as fp:json.dump(d,fp,ensure_ascii=False,indent=2)
def log(s):
 with (V/'progress.md').open('a',encoding='utf8')as fp:fp.write(str(datetime.datetime.now())+' '+s+'\n\n')
def rows(name):
 p=RUN/(name+'.jsonl')
 return [json.loads(s) for s in p.read_text('utf8').splitlines()if s] if p.exists()else[]
case=read(V/'commission.json')['project'];site=case['layout_site']
for k,face in [('R','msyh'),('B','msyhbd')]:fm.registerFont(TTFont(k,'C:/Windows/Fonts/'+face+'.ttc',subfontIndex=0))
I='#242729';S='#61686C';R='#A42F23';L='#BCC0BF';T='#126568';paper='#F4F4EF';W,H=1080,1410
def new(path):
 global c
 assert not path.exists()
 c=canvas.Canvas(str(path),pagesize=(W,H))
 c.setAuthor('MediPlan');c.setTitle('门诊层设计 · 第 14 专项')
def word(x,y,t,s=22,col=I,face='R',align='l',width=0):
 t=str(t)
 if width:s=min(s,width/max(.1,fm.stringWidth(t,face,1)))
 c.setFont(face,s);c.setFillColor(C(col))
 {'c':c.drawCentredString,'l':c.drawString,'r':c.drawRightString}[align](x,H-y,t)
def mid(x,y,t,s=20,col=I,b=False,w=0):word(x,y,t,s,col,'B'if b else 'R','c',w)
def line(x,y,X,Y,col=I,sw=1,d=()):
 c.setLineWidth(sw);c.setStrokeColor(C(col));c.setDash(d);c.line(x,H-y,X,H-Y);c.setDash([])
def box(x,y,w,h,fill=paper,stroke=None,sw=1):
 if fill:c.setFillColor(C(fill))
 if stroke:c.setStrokeColor(C(stroke));c.setLineWidth(sw)
 c.rect(x,H-y-h,w,h,fill=bool(fill),stroke=bool(stroke))
def dot(x,y,r=6,col=R):
 c.setFillColor(C(col));c.circle(x,H-y,r,fill=1,stroke=0)
def para(x,y,t,w=970,s=22,leading=37,col=I):
 row=''
 for ch in str(t):
  if ch=='\n' or fm.stringWidth(row+ch,'R',s)>w:
   word(x,y,row,s,col);y+=leading;row=''
  if ch!='\n':row+=ch
 if row:word(x,y,row,s,col)
 return y+leading
def page(n,tag,title,sub,note):
 word(52,58,'MEDIPLAN    /    14',21,R,'B');word(1028,58,tag+'     /     '+str(n).zfill(2),20,I,'B','r')
 line(52,79,1028,79,I,2)
 word(50,148,title,46,I,'B',width=978);word(52,197,sub,23,S,width=974)
 line(52,1337,1028,1337,I,1.5);word(52,1379,note,18,R,'B',width=776)
 word(1028,1379,'2026.12.24',18,S,'R','r')
def sec(y,key,title):
 line(52,y-38,1028,y-38,L,1)
 word(52,y,key,20,R,'B');word(124,y,title,25,I,'B',width=894)
def sitepage():
 page(1,'委托与基址','中型综合医院门诊层','300 床    /    全院约 40,000 ㎡    /    门诊层策划 1,500 至 2,500 ㎡','匿名模拟委托    /    来向只表示场地条件，建筑门位由设计决定')
 def pt(a,b):return 168+6.85*a,902-6.85*b
 for zone,color,lw,dash in [(site['boundary'],I,2.5,()),(site['buildable_areas'][0],S,1.7,(8,5))]:
  pts=zone['polygon']['exterior']
  for a,b in zip(pts,pts[1:]):line(*pt(*a),*pt(*b),color,lw,dash)
 for item in site['entrance_anchors']:
  x,y=pt(*item['point']);dot(x,y,7)
  dx,dy={'main':(-64,8),'staff':(0,-24),'logistics':(0,43),'waste':(0,43)}[item['id']]
  mid(x+dx,y+dy,item['label'],22,R,True)
 mid(530,577,'可建范围',34,I,True);mid(530,626,'场地边界为实线，退界为虚线',22,S)
 mid(975,300,'N',24,I,True);line(975,317,975,393,I,2);line(965,352,975,317,I,4);line(985,352,975,317,I,1.4)
 for i in range(2):box(170+i*68.5,933,68.5,7,I if i==0 else '#FFFFFF',I)
 for i,t in enumerate(['0','10','20 m']):mid(170+i*68.5,971,t,17)
 sec(1050,'01','本层功能')
 para(52,1102,case['demand'],970,23,38)
 sec(1245,'02','待推演的需求')
 word(52,1297,'未指定房间数量、客流、精确房间面积、组团方位或建筑形态。场地为匿名 M 条件。',21,S,width=974)
 c.showPage()
def render(path,idx,dst,ratio=.85):
 with fitz.open(path)as f:f[idx].get_pixmap(matrix=fitz.Matrix(ratio,ratio)).save(dst)
def preflight():
 p=V/'free/commission.pdf'
 new(p);sitepage();c.save()
 log('自动审批拒绝真实启动，先前授权问题未明确外发目标及数据范围。已查运行目录不存在，0 次实际请求，0 元。待明确授权。委托与匿名场地图见 previews/round01.png。')
 render(p,0,V/'previews/round01.png')
if __name__=='__main__' and sys.argv[1:]==['site']:preflight()
