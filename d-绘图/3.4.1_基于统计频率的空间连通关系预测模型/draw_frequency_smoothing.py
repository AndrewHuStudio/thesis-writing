"""运行 python draw_frequency_smoothing.py，需 Pillow、resvg-py、微软雅黑和 Times New Roman。
图解 models/relation.py 中的 Frequency。饼图使用正式训练集的正负例数，矩阵色阶为示意。
"""
from math import sin, cos, tau
from pathlib import Path
from io import BytesIO
import xml.etree.ElementTree as ET

from PIL import Image
import resvg_py

OUT = Path(__file__).resolve().parent
TITLE = '基于统计频率的空间连通关系预测模型'
stem = OUT / (TITLE + '_分层平滑版')
ink, gray = '#272c32', '#555c61'
blue, yellow, peach = '#b4e4f9', '#fff09d', '#f8dbc0'
accent = '#b57645'
svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='146.6mm',
                 height='36.65mm', viewBox='0 0 1120 280')
ET.SubElement(svg, 'title').text = TITLE
ET.SubElement(svg, 'desc').text = (
    '训练仅使用有效标注空间对（正例和负例），未知关系不参与。用途与完整语义均取无序组合。'
    '全局频率平滑用途组合，后者再平滑完整语义组合。'
    '局部矩阵两轴均为同一用途下的完整语义类别，色阶为示意。饼图按训练集正负例数绘制。'
    '预测仅使用新空间对语义及训练统计。虚线表示候选关系。')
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


def symbol(x, y, sub):
    x -= 7 if sub == 'ij' else 5
    font = 'Times New Roman'
    text(x,y,'p',30,font).set('font-style','italic')
    index = text(x+(18 if sub=='ij' else 15),y+7,sub,20,font)
    if sub != '0':
        index.set('font-style','italic')
    if sub == 'ij':
        add('path', d=f'M{x-4} {y-17} l5 -4 l5 4', fill='none', stroke=ink, stroke_width=1.7)


def node(x,y,color,r=17):
    add('circle', cx=x, cy=y, r=r, fill=color, stroke='#42474a', stroke_width=1.6)


def heat(x, y, step, levels):
    palette = ['#edf4f7','#d3e6ee','#a9cfdf','#7fb3c9','#538ea9']
    for i,row in enumerate(levels):
        for j,tone in enumerate(row):
            rect(x+j*step,y+i*step,step,step,palette[tone],'white',1.6)
    rect(x,y,step*len(levels),step*len(levels),'none',gray,1.1)


rect(0,0,1120,280,'white')
group('unordered-training-pair')
text(134,31,'74 维空间语义特征')
for y,color,sub in [(84,blue,'i'),(150,yellow,'j')]:
    node(32,y,color)
    text(65,y+6,'x',25,'Times New Roman').set('font-style','italic')
    text(75,y+12,sub,18,'Times New Roman').set('font-style','italic')
    rect(88,y-13,100,26,color,gray,1.35)
    for x in (104,120,156,172):
        line(x,y-13,x,y+13,'#808b90',1)
    for x in (130,138,146):
        add('circle',cx=x,cy=y,r=1.75,fill=gray)
add('path', d='M197 70 q11 0 11 11 v24 q0 12 12 12 q-12 0 -12 12 v24 q0 11 -11 11',
    fill='none',stroke=gray,stroke_width=1.8)
text(134,211,'仅使用有效标注空间对')
arrow(229,303)
text(267,97,'无序空间对',18)

group('global-frequency')
text(380,31,'全局连通频率')
node(380,117,blue,49)
# formal-20261207 训练集。扇区表示样本占比，p₀ 由正文公式平滑得到。
positive, negative = 8463, 7958
angle = tau * negative / (positive + negative)
end = (380 + 49*sin(angle), 117 - 49*cos(angle))
add('path', d=f'M380 117 V68 A49 49 0 0 1 {end[0]:.4f} {end[1]:.4f} Z',
    fill=peach,stroke=gray,stroke_width=1.25)
symbol(380,210,'0')
text(357,123,'正例',17)
text(405,123,'负例',17)
arrow(411,554,211)
text(482,199,'全局频率平滑',17)

group('unordered-use-frequency')
text(584,31,'空间用途组合频率')
# 色阶示意。两个轴使用相同的用途顺序。
uses = [[1,2,0,3],[2,0,1,4],[0,1,3,2],[3,4,2,1]]
assert uses == [list(row) for row in zip(*uses)]
heat(528,61,28,uses)
rect(612,145,28,28,'none',accent,3)
symbol(584,210,'u')

group('exact-semantic-combinations')
text(804,31,'完整语义组合估计')
line(642,145,748,61,accent,1.35,'5 4')
line(642,173,748,173,accent,1.35,'5 4')
arrow(617,770,211)
text(694,199,'用途组合频率平滑',17)
# 放大同用途的对角单元。两轴沿用相同的完整语义顺序。
exact = [[1,3,2],[3,2,4],[2,4,1]]
assert exact == [list(row) for row in zip(*exact)]
heat(748,61,112/3,exact)
rect(748+112/3,61+112/3,112/3,112/3,'none',accent,2.7)
symbol(804,210,'ij')

group('candidate-score')
arrow(883,927)
line(962,117,1085,117,ink,2,'7 4')
node(962,117,blue,20)
node(1085,117,yellow,20)
symbol(1024,97,'ij')

group('panel-titles')
for x,label in [(142,'(a) 空间语义组合'),(595,'(b) 分层平滑估计'),(1000,'(c) 空间连通关系预测')]:
    text(x,264,label,22)

ET.indent(svg)
path = stem.with_suffix('.svg')
ET.ElementTree(svg).write(path,encoding='utf-8',xml_declaration=True)
ET.parse(path)
svg.set('width','3464')
svg.set('height','866')
data = resvg_py.svg_to_bytes(svg_string=ET.tostring(svg,encoding='unicode'),dpi=600)
img = Image.open(BytesIO(data)).convert('RGB')
assert img.size == (3464,866), img.size
img.save(stem.with_suffix('.png'),dpi=(600,600))
