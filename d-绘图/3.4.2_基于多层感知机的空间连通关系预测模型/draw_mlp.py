"""运行 python draw_mlp.py 生成同目录的 SVG 和 600 DPI PNG。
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
stem = Path(__file__).resolve().parent / TITLE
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


def arrow(x, u, y=117):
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


def layer(x,y,dims):
    rect(x-45,y-31,90,62,lavender,outline,1.35)
    text(x,y-5,'Linear',21,'Arial')
    dimensions(x,y+20,dims)


def dimensions(x,y,dims):
    label = text(x,y,'',22,roman)
    for token in dims:
        child = ET.SubElement(label,'tspan')
        if token == 'd':
            child.set('font-style','italic')
        child.text = token


def parameters(x,k):
    # 虚线表示上下两次运算复用同一组权重与偏置。
    for start,end in [(123,139),(171,187)]:
        line(x,start,x,end,outline,1.8,'4 3')
    variable(x-15,162,'W',str(k),23)
    text(x+1,161,',',19,roman)
    variable(x+21,162,'b',str(k),23)


rect(0,0,1320,330,'white')
group('semantic-input')
text(108,34,'74 维空间语义特征',21)
for y,col,idx,name in [(90,blue,'i','诊室'),(220,yellow,'j','通道')]:
    node(35,y,col,18)
    text(35,y+45,name,20)
    variable(76,y+7,'x',idx)
    vector(98,y,100,col,5,True)
    arrow(202,228,y)

group('shared-encoder')
text(401,34,'共享参数的两层全连接编码器',21)
for y,col,idx in [(90,blue,'i'),(220,yellow,'j')]:
    layer(276,y,'(74, d)')
    arrow(324,349,y)
    # ReLU 只出现在第一层之后。
    line(373,y-25,373,y+5,gray,1.2)
    line(351,y,398,y,gray,1.2)
    path(f'M352 {y} H373 l22 -22','#3a6381',3)
    text(374,y+26,'ReLU',19,'Arial')
    arrow(402,426,y)
    layer(474,y,'(d, d)')
    arrow(522,547,y)
    vector(551,y,72,col,4)
    variable(587,y-23,'h',idx)
parameters(276,1)
parameters(474,2)
dimensions(374,162,'d = 64')

group('symmetric-operations')
text(753,34,'对称特征构建',21)
# 两个输入各自送入两个运算。交叉处留白，不表示融合。
path('M626 90 H637 L680 220 H691')
path('M626 220 H637 L680 90 H691','white',6)
path('M626 220 H637 L680 90 H691')
for y in (90,220):
    arrow(626,698,y)
    add('circle',cx=637,cy=y,r=2.8,fill=gray)
for y,col,name in [(90,peach,'绝对差'),(220,green,'逐元素乘积')]:
    text(753,y-22,name,20)
    variable(725,y+8,'h','i')
    variable(780,y+8,'h','j')
    if col==peach:
        for x in (705,800):
            line(x,y-14,x,y+14,ink,1.6)
        text(752,y+8,'−',25,roman)
    else:
        add('circle',cx=752,cy=y-1,r=8,stroke=ink,stroke_width=1.6,fill='none')
        add('circle',cx=752,cy=y-1,r=2.3,fill=ink)
    vector(717,y+38,72,col,4)

group('concatenation')
text(906,34,'特征拼接',21)
path('M794 128 H803 Q812 128 812 137 V146 Q812 155 821 155')
path('M794 258 H803 Q812 258 812 249 V164 Q812 155 821 155')
arrow(819,839,155)
vector(842,155,64,peach,4)
vector(906,155,64,green,4)
variable(906,122,'z','ij')
dimensions(906,202,'2d')
line(974,155,1000,155)

group('mlp-decoder')
text(1066,34,'MLP 解码器',21)
for y,dims in [(87,'(2d, d)'),(223,'(d, 1)')]:
    layer(1066,y,dims)
text(1066,162,'ReLU',20,'Arial')
for y in (121,169):
    line(1066,y,1066,y+12)
    add('polygon',points=f'1061,{y+11} 1071,{y+11} 1066,{y+20}',fill=gray)
path('M1000 155 V87 H1008')
arrow(1007,1019,87)
path('M1112 223 H1130 V155 H1137')
arrow(1136,1153,155)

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
