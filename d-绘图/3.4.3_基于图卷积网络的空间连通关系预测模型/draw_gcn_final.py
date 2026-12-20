"""运行 python draw_gcn_final.py 生成同目录的 SVG 和 600 DPI PNG。
依赖 Pillow、resvg-py，使用微软雅黑、Times New Roman 和 Arial。
对应 models/relation.py 的 RelationNetwork(use_graph=True) 和 PairNetwork，
以及 training/engine.py 的标准 GCN。formal-20261207 的隐藏维度为 64。
"""
from io import BytesIO
from pathlib import Path
import json
import xml.etree.ElementTree as ET

from PIL import Image
import resvg_py

TITLE = '基于图卷积网络的空间连通关系预测模型'
stem = Path(__file__).resolve().parent / (TITLE + '_最终版')
ink, gray = '#272c32', '#555c61'
blue, yellow = '#b4e4f9', '#fff09d'
peach, green = '#f7d5b6', '#cedfa8'
lavender, outline = '#e1e5f5', '#969fca'
roman = 'Times New Roman'
svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='146.6mm',
                 height='36.65mm', viewBox='0 0 1400 350')
ET.SubElement(svg, 'title').text = TITLE
ET.SubElement(svg, 'desc').text = (
    '样本76的建筑领域先验图（仅绘图省略三个孤立节点，保留全部先验边），两层共用添加自环并对称归一化后的邻接矩阵。'
    '第一层聚合、线性变换和 ReLU，第二层聚合后线性变换。矩阵色块为示意。'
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


def vector(x,y,w,color,cells):
    rect(x,y-13,w,26,color,gray,1.3)
    for k in range(1,cells):
        line(x+k*w/cells,y-13,x+k*w/cells,y+13,'#859193',1)


def path(d,color=gray,width=1.6):
    add('path',d=d,fill='none',stroke=color,stroke_width=width,stroke_linejoin='round')


def dimensions(x,y,dims):
    label = text(x,y,'',22,roman)
    for token in dims:
        child = ET.SubElement(label,'tspan')
        if token in ('d','N'):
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


def polygon(points,fill,stroke=gray,sw=1):
    add('polygon',points=' '.join(f'{x},{y}' for x,y in points),fill=fill,
        stroke=stroke,stroke_width=sw,stroke_linejoin='round')


def cube(x,level):
    # 矩阵正面保留原图的四列五行，色块不表示具体的特征值。
    palette = [blue,yellow,peach,green,'#ededed','#ced4f0','#d5eae3','#fee6ca']
    tiles = [
        ['0000','1111','2222','3333','4444'],
        ['0560','7163','2572','3610','4506'],
        ['6057','3516','7620','0365','5276']
    ][level]
    y,w,h,d = 149,96,100,26
    edge = '#889399'
    polygon([(x,y),(x+d,y-d),(x+w+d,y-d),(x+w,y)],'#f2f2f2')
    for i,row in enumerate(tiles):
        a = y+20*i
        for j,code in enumerate(row):
            rect(x+j*24,a,24,20,palette[int(code)],edge,.85)
        polygon([(x+w,a),(x+w+d,a-d),(x+w+d,a+20-d),(x+w,a+20)],
                palette[int(row[-1])],edge,.85)
    for t in (24,48,72):
        line(x+t,y,x+t+d,y-d,edge,.9)
    for t in (d/3,2*d/3):
        line(x+t,y-t,x+w+t,y-t,edge,.9)
        line(x+w+t,y-t,x+w+t,y+h-t,edge,.9)
    polygon([(x,y),(x+d,y-d),(x+w+d,y-d),(x+w+d,y+h-d),(x+w,y+h),(x,y+h)],'none',ink,1.45)
    path(f'M{x} {y} h{w} v{h} M{x+w} {y} l{d} -{d}',ink,1.3)
    center = x+60
    name = ['初始空间语义特征','第一层节点特征','第二层节点特征'][level]
    text(center,275,name,20)
    if level:
        text(center-48,302,'H',25,roman).set('font-style','italic')
        text(center-27,293,f'({level})',16,roman)
        dimensions(center+26,302,'(N × d)')
    else:
        text(center-48,302,'X',25,roman).set('font-style','italic')
        dimensions(center+17,302,'(N × 74)')


def prior_graph():
    # 仅用先验图的边。坐标为排版位置，和建筑的几何信息无关。
    dataset = stem.parents[2]/'m-MediGraph'/'datasets'
    with (dataset/'prior_graph/graphs.jsonl').open(encoding='utf8') as f:
        graph = next(p for p in map(json.loads,f) if p['sample_id']=='76')
    xy = [(220,20),(264,91),(232,91),(522,32),(458,17),(342,15),
          (381,13),(347,91),(280,11),(207,74),(395,92),(321,77),
          (421,19),(487,86),(522,88),(255,49),(448,63),(311,46)]
    xy = [(x,round(11+(y-11)*.79)) for x,y in xy]
    assert graph['space_ids'] == [f'S{k:03d}' for k in range(1,19)]
    assert len(graph['edges'])==23
    for i,j,rule in graph['edges']:
        line(*xy[i],*xy[j],'#939ea6',1.45)
    colors = [green,peach,green,peach,yellow,blue,blue,blue,peach,
              lavender,blue,peach,blue,lavender,green,yellow,yellow,green]
    active = {idx for i,j,_ in graph['edges'] for idx in (i,j)}
    assert len(active) == 15
    for k,((x,y),color) in enumerate(zip(xy,colors,strict=True)):
        if k not in active:
            continue
        add('circle',id=graph['space_ids'][k],cx=x,cy=y,r=7.3,
            fill=color,stroke=gray,stroke_width=1.15)
    text(363,108,'建筑领域先验图',21)
    for x in (212,506):
        text(x,125,'A',24,roman).set('font-style','italic')
        path(f'M{x-4} 105 l5 -4 l5 4',ink,1.45)
    for start,bend,dest,stop in [(201,170,224,156),(536,556,495,164)]:
        add('path',d=f'M{start} 48 H{bend} V137 H{dest} V{stop-9}',
            fill='none',stroke=ink,stroke_width=1.9,stroke_dasharray='5 4',stroke_linejoin='round')
        polygon([(dest-5,stop-10),(dest,stop),(dest+5,stop-10)],ink,ink)


rect(0,0,1400,350,'white')
group('domain-prior')
prior_graph()
for level,x in enumerate([27,303,565]):
    group(['semantic-features','first-hidden','second-hidden'][level])
    cube(x,level)

group('graph-convolutions')
arrow(153,180,190)
rect(183,159,82,62,lavender,outline,1.5)
text(224,184,'GCN',21,'Arial')
text(224,209,'+ ReLU',19,'Arial')
arrow(268,300,190)
arrow(429,457,190)
rect(460,168,70,44,lavender,outline,1.5)
text(495,197,'GCN',21,'Arial')
arrow(533,562,190)

group('node-pair')
for y,color,sub in [(148,blue,'i'),(232,yellow,'j')]:
    arrow(692,719,y)
    vector(722,y,74,color,4)
    variable(759,y-33,'h',sub)

group('symmetric-features')
text(916,75,'对称特征构建',21)
path('M801 148 H815 V232 H801 M815 190 H832 M832 148 V232')
for y,color,label in [(148,peach,'绝对差'),(232,green,'逐元素乘积')]:
    arrow(832,852,y)
    rect(856,y-21,120,42,color)
    term(916,y+6,y==232)
    text(916,y+47,label,19)
path('M980 148 H995 V232 H980')
arrow(995,1022,190)

group('concatenation')
text(1077,75,'特征拼接',21)
vector(1025,190,52,peach,3)
vector(1077,190,52,green,3)
variable(1077,159,'z','ij')
dimensions(1077,235,'2d')
arrow(1132,1156,190)
group('pair-decoder')
rect(1159,168,68,44,lavender,outline,1.5)
text(1193,197,'MLP',21,'Arial')
path('M1230 190 H1239 Q1247 190 1247 182 V158 Q1247 150 1255 150')
arrow(1255,1299,150)

group('candidate-score')
text(1310,75,'预测得分（logit）',20)
line(1281,207,1369,207,ink,2,'7 4')
for cx,color,sub in [(1281,blue,'i'),(1369,yellow,'j')]:
    node(cx,207,color,21)
    variable(cx,212,'v',sub,25)
variable(1325,159,'s','ij',30)


group('panel-titles')
for x,label in [(148,'(a) 空间语义与先验图输入'),(490,'(b) 图卷积与空间特征学习'),
                (1048,'(c) 对称特征解码与关系预测')]:
    text(x,338,label,23)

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
