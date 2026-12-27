from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
im=Image.new('RGB',(1550,1050),'white');d=ImageDraw.Draw(im);ink='#333333';gray='#777777';red='#B23A3F';light='#F3F3F3'
def box(x,y,w,h,title,detail=None,color=ink,fill=light):
 d.rounded_rectangle((x,y,x+w,y+h),radius=9,outline=color,fill=fill,width=2)
 d.text((x+w/2,y+(18 if detail else h/2)),title,font=f(26),fill=color,anchor='mt' if detail else 'mm')
 if detail:d.text((x+w/2,y+51),detail,font=f(21),fill=gray,anchor='mt')
def arrow(x1,y1,x2,y2,color=gray):
 d.line((x1,y1,x2,y2),fill=color,width=3)
 # vertical arrow
 d.polygon([(x2,y2),(x2-8,y2-14),(x2+8,y2-14)],fill=color)
d.text((40,24),'空间节点语义编码｜维数与信息来源',font=f(41),fill=ink)
d.text((40,84),'同一42类用途、6类组织形式、14类功能分区；只替换基础节点语义向量',font=f(25),fill=gray)
d.text((40,145),'原74维（归档固定参考）',font=f(29),fill=ink)
x=40
for title,detail,w,color in [('用途','42',300,ink),('组织形式','6',235,ink),('确认状态','1',235,gray),('作用域','10',245,gray),('功能分区','15（含不适用）',400,ink)]:
 box(x,193,w,83,title,detail,color);x+=w+15
d.text((40,298),'保留两种编码完全相同的原始分类信息　·　未判定/不适用类别在对应块为零',font=f(25),fill=ink)
for i,(t,v,w) in enumerate([('用途','42类',430),('空间组织形式','6类',430),('功能分区','14类',430)]):box(40+i*500,345,w,85,t,v)
# Branch split
for start in (255,755,1255):arrow(start,430,start,462)
d.line((255,462,1255,462),fill='#888888',width=2)
arrow(370,462,370,500);arrow(1170,462,1170,500,red)
box(50,503,650,90,'62维独热（42+6+14）','非学习，保留直接类别指示值',ink)
box(850,503,650,90,'28维学习嵌入（16+4+8）','42×16 + 6×4 + 14×8＝808参数',red)
d.text((370,617),'虚拟节点：原类别多热表示',font=f(22),fill=gray,anchor='mt')
d.text((1170,617),'虚拟节点：激活类别嵌入相加',font=f(22),fill=gray,anchor='mt')
arrow(370,650,370,679);arrow(1170,650,1170,679,red)
box(50,682,650,95,'153维节点输入','62维语义 + 91维冻结历史与组织特征')
box(850,682,650,95,'119维节点输入','28维语义 + 91维冻结历史与组织特征',red)
d.text((775,795),'同一47维候选对结构特征、同一类型先验图、同一训练和测试划分',font=f(26),fill=ink,anchor='mt')
d.line((370,777,370,846),fill='#999',width=2);d.line((1170,777,1170,846),fill='#999',width=2);d.line((370,846,1170,846),fill='#999',width=2)
arrow(775,846,775,872)
box(410,874,730,74,'匹配 MLP / GCN → 空间直接通行关系预测',None,ink)
d.text((45,985),'仅删除基础向量内的确认状态、作用域及“不适用”独热位；先验和结构特征仍可能依赖原字段。',font=f(21),fill=gray)
im.save(P/'空间语义编码结构示意.png')

