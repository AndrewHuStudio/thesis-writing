"""运行 python draw_mlp_simple.py 生成同目录的 SVG 和 600 DPI PNG。
依赖 Pillow、resvg-py，使用微软雅黑、Times New Roman 和 Arial。
对应 models/relation.py 的 RelationNetwork(use_graph=False) 和 PairNetwork，
以及 training/engine.py 的标准 MLP。formal-20261207 的隐藏维度为 64。
"""
from io import BytesIO
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image
import resvg_py

TITLE = '基于多层感知机的空间连通关系预测模型'
stem = Path(__file__).resolve().parent / (TITLE + "_精简版")
ink, gray = '#272c32', '#555c61'
blue, yellow = '#b4e4f9', '#fff09d'
peach, green = '#f7d5b6', '#cedfa8'
lavender, outline = '#e1e5f5', '#969fca'
roman = 'Times New Roman'
svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='146.6mm',
                 height='36.65mm', viewBox='0 0 1320 330')
ET.SubElement(svg, 'title').text = TITLE
ET.SubElement(svg, 'desc').text = (
    '两个节点分别用同一编码器 Linear(74,d) → ReLU → Linear(d,d) 得到隐藏向量。'
    'z_ij = Concat(|h_i − h_j|, h_i ⊙ h_j)。'
    '解码器 Linear(2d,d) → ReLU → Linear(d,1) 输出原始排序得分 s_ij = s_ji。'
    '虚线连接的彩色节点表示候选关系。向量色块为示意。')
g = svg


def group(name):
    global g
    g = ET.SubElement(svg, 'g', id=name)


def add(tag, **attrs):
    return ET.SubElement(g, tag, {k.replace('_', '-'): str(v) for k, v in attrs.items()})


def rect(x, y, w, h, color, stroke='none', sw=1):
    return add('rect', x=x, y=y, width=w, height=h, fill=color, stroke=stroke, stroke_width=sw)


def line(x, y, u, v, color=gray, w=1.55, dash='none'):
    add('line', x1=x, y1=y, x2=u, y2=v, stroke=color, stroke_width=w, stroke_dasharray=dash)


def arrow(x, u, y):
    line(x, y, u-9, y)
    add('polygon', points=f'{u-10},{y-5.5} {u},{y} {u-10},{y+5.5}', fill=gray)


def text(x, y, value, size=20, font='Microsoft YaHei'):
    el = add('text', x=x, y=y, font_family=font, font_size=size, fill=ink, text_anchor='middle')
    el.text = value
    return el


def node(x,y,color,r=17):
    add('circle', cx=x, cy=y, r=r, fill=color, stroke='#42474a', stroke_width=1.6)


def variable(x, y, name, sub, size=28):
    text(x-5,y,name,size,roman).set('font-style','italic')
    index = text(x+(12 if len(sub)>1 else 7),y+6,sub,size*.72,roman)
    if not sub.isdigit():
        index.set('font-style','italic')


def vector(x,y,w,color,cells,ellipsis=False):
    rect(x,y-13,w,26,color,gray,1.3)
    for k in range(1,cells):
        line(x+k*w/cells,y-13,x+k*w/cells,y+13,'#859193',1)
    if ellipsis:
        for dx in (-6,0,6):
            add('circle',cx=x+w/2+dx,cy=y,r=1.6,fill=gray)


def path(d,color=gray,width=1.6):
    add('path',d=d,fill='none',stroke=color,stroke_width=width,stroke_linejoin='round')


def dimensions(x,y,dims):
    label = text(x,y,'',22,roman)
    for token in dims:
        child = ET.SubElement(label,'tspan')
        if token == 'd':
            child.set('font-style','italic')
        child.text = token


def term(x,y,product):
    variable(x-28,y,'h','i')
    variable(x+28,y,'h','j')
    if product:
        add('circle',cx=x,cy=y-7,r=8,stroke=ink,stroke_width=1.6,fill='none')
        add('circle',cx=x,cy=y-7,r=2.3,fill=ink)
    else:
        for side in (-45,45):
            line(x+side,y-20,x+side,y+7,ink,1.6)
        text(x,y,'−',25,roman)


rect(0,0,1320,330,'white')
group('semantic-input')
text(108,34,'74 维空间语义特征',21)
for y,col,idx,name in [(90,blue,'i','诊室'),(220,yellow,'j','通道')]:
    node(35,y,col,18)
    text(35,y+45,name,20)
    variable(76,y+7,'x',idx)
    vector(98,y,100,col,5,True)

group('shared-encoder')
text(388,34,'共享参数的两层全连接编码器',21)
# 两组独立的输入输出端口，共用同一组线性映射。
for y,port,col,idx in [(90,128,blue,'i'),(220,182,yellow,'j')]:
    path(f'M202 {y} H218 V{port} H230')
    arrow(229,248,port)
    path(f'M528 {port} H543 V{y} H550')
    arrow(548,566,y)
    vector(569,y,70,col,4)
    variable(603,y-31,'h',idx)
rect(249,107,278,96,lavender,outline,1.4)
for x,dims in [(295,'(74, d)'),(481,'(d, d)')]:
    text(x,150,'Linear',22,'Arial')
    dimensions(x,181,dims)
arrow(331,354,155)
text(388,162,'ReLU',21,'Arial')
arrow(422,445,155)
dimensions(388,245,'d = 64')

group('symmetric-operations')
text(797,34,'对称特征构建',21)
# 隐藏向量先成对，再把同一对输入送到两个运算分支。
path('M644 90 H663 V220 H644 M663 155 H690 M690 112 V198')
arrow(690,717,112)
arrow(690,717,198)
add('circle',cx=690,cy=155,r=2.7,fill=gray)
for y,label,color in [(112,'绝对差',peach),(198,'逐元素乘积',green)]:
    rect(723,y-17,117,34,color)
    text(781.5,y+7,label,20)
path('M845 112 H860 V198 H845')
arrow(860,884,155)
vector(887,155,50,peach,3)
vector(937,155,50,green,3)
text(937,117,'特征拼接',20)
dimensions(937,202,'2d')

group('pair-expression')
g.set('transform','translate(0 14)')
variable(681,244,'z','ij',29)
text(716,244,'=',26,roman)
text(740,245,'[',34,roman)
term(798,244,False)
for x in (858,863):
    line(x,222,x,253,ink,1.6)
term(916,244,True)
text(971,245,']',34,roman)

group('mlp-decoder')
text(1074,34,'MLP 解码器',21)
arrow(990,1010,155)
rect(1012,115,124,80,lavender,outline,1.4)
dimensions(1033,148,'2d')
arrow(1049,1066,141)
dimensions(1075,148,'d')
arrow(1086,1104,141)
dimensions(1118,148,'1')
text(1075,179,'ReLU',19,'Arial')
arrow(1137,1157,155)

group('candidate-score')
text(1229,34,'空间连通关系',21)
text(1229,63,'预测得分（logit）',20)
line(1179,155,1281,155,ink,2,'7 4')
node(1179,155,blue,19)
node(1281,155,yellow,19)
variable(1230,131,'s','ij',30)
variable(1194,225,'s','ij',30)
text(1230,225,'=',26,roman)
variable(1264,225,'s','ji',30)

group('panel-titles')
for x,label in [(117,'(a) 空间语义特征输入'),(425,'(b) 空间节点特征学习'),
                (970,'(c) 空间对称特征解码与关系预测')]:
    text(x,312,label,23)

ET.indent(svg)
# 清除 XML 缩进在数学行内引入的额外空白。
for label in svg.iter('text'):
    if len(label):
        label.text = ''
        for child in label:
            child.tail = ''
path = stem.with_suffix('.svg')
ET.ElementTree(svg).write(path,encoding='utf-8',xml_declaration=True)
ET.parse(path)
svg.set('width','3464')
svg.set('height','866')
data = resvg_py.svg_to_bytes(svg_string=ET.tostring(svg,encoding='unicode'),dpi=600)
img = Image.open(BytesIO(data)).convert('RGB')
assert img.size == (3464,866), img.size
img.save(stem.with_suffix('.png'),dpi=(600,600))
