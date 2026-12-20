"""Python 3.10+ | pip install numpy Pillow resvg-py
运行 python draw_frequency.py。使用仓库正式划分和原始训练标注，字体为微软雅黑与 Times New Roman。
不读取留出样本通行标签做预测。矩阵中的行数 N 指节点数，公式中的 N 指有效训练对数。
"""
from collections import Counter
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from itertools import combinations
import json
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
import resvg_py

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
D = ROOT / 'm-MediGraph' / 'datasets'
TITLE = '基于统计频率的空间连通关系预测模型'


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


split = read(D/'splits.json')
assert sha256((D/'splits.json').read_bytes()).hexdigest() == (
    '960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72')
for name in ('features/node_features.npy', 'features/node_features_index.json',
             'access_review/direct_access.jsonl', 'access_review/supervision_scope.jsonl'):
    assert sha256((D/name).read_bytes()).hexdigest() == split['assets_sha256'][name]
train = set(split['partitions']['train'])
assert '02' in train and '09' in split['partitions']['test']
features = np.load(D/'features/node_features.npy')
index = read(D/'features/node_features_index.json')
assert features.shape[1] == 74 and index['blocks']['type']['stop'] == 42


def rows(plan):
    return dict(zip(plan['space_ids'], features[plan['row_start']:plan['row_stop']], strict=True))


plans = {p['sample_id']: rows(p) for p in index['plans']}
strength = 4  # formal-20261207/Frequency.pt, config.frequency_strength


def key(a, b):
    return tuple(sorted((a, b)))


def use(row):
    return int(row[:42].argmax()) if row[:42].any() else -1


def signature(row):
    return np.packbits(row).tobytes().hex()


def training_records(name):
    with (D/'access_review'/name).open(encoding='utf8') as f:
        return {r['sample_id']: r for r in map(json.loads, f) if r['sample_id'] in train}


def counts():
    access = training_records('direct_access.jsonl')
    scope = training_records('supervision_scope.jsonl')
    totals, positives = Counter(), Counter()
    for sid in sorted(train):
        pos = {key(*pair) for pair in access[sid]['access']}
        local = {key(*pair) for area in scope[sid]['areas']
                 for pair in combinations(area['space_ids'], 2)}
        neg = local - pos
        assert len(neg) == scope[sid]['counts']['negative_pairs']
        if sid == '02':
            assert ('S060', 'S256') in pos
        for a, b in pos | neg:
            x, y = plans[sid][a], plans[sid][b]
            for k in ('all', key(use(x), use(y)), key(signature(x), signature(y))):
                totals[k] += 1
                positives[k] += int((a, b) in pos)
    return {k: (positives[k], v) for k, v in totals.items()}


stats = counts()
P, N = stats['all']
assert (P, N) == (8463, 16421)
base = (P + 1)/(N + 2)


def smooth(k, parent):
    pos, n = stats.get(k, (0, 0))
    return (pos + strength*parent)/(n + strength)


def score(x, y):
    prior = smooth(key(use(x), use(y)), base)
    return smooth(key(signature(x), signature(y)), prior)


target = plans['09']['S231'], plans['09']['S232']
pu = smooth((4, 5), base)
assert stats[4, 5] == (618, 744)
assert score(*target) == score(*target[::-1])


def example(scope, zone):
    pair = np.zeros((2, 74), dtype='uint8')
    pair[0, [4, 46]] = 1
    pair[1, [5, 45]] = 1
    pair[:, [48, scope, zone]] = 1
    return pair


examples = [example(54, 60), example(49, 64), example(57, 61)]
assert np.array_equal(target, examples[0])

ink, gray, rule = '#272c32', '#515960', '#64696e'
blue, yellow, peach, green = '#b4e4f9', '#fff09d', '#f8dbc0', '#d5dd9d'
accent, teal = '#b06435', '#326d83'
svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='180mm',
                 height='45mm', viewBox='0 0 1440 360')
ET.SubElement(svg, 'title').text = TITLE
ET.SubElement(svg, 'desc').text = (
    '正式划分 20261207。训练案例02，预测样本09 S231、S232。用途矩阵为子矩阵。'
    '向量色块示意。完整语义示例均为已确认的房间与开放空间，依次同属门诊、急诊、共享医技。'
    '全局 N 为有效训练对数。预测只查询训练计数，不使用目标通行标签。')
g = svg


def group(name):
    global g
    g = ET.SubElement(svg, 'g', id=name)


def add(tag, **attrs):
    return ET.SubElement(g, tag, {k.replace('_', '-'): str(v) for k, v in attrs.items()})


def rect(x, y, w, h, fill, stroke='none', sw=1):
    return add('rect', x=x, y=y, width=w, height=h, fill=fill, stroke=stroke, stroke_width=sw)


def line(x, y, u, v, color=rule, w=1.3, dash='none'):
    add('line', x1=x, y1=y, x2=u, y2=v, stroke=color, stroke_width=w, stroke_dasharray=dash)


def poly(points, fill, stroke='none', w=1):
    return add('polygon', points=' '.join(f'{x:.2f},{y:.2f}' for x, y in points),
               fill=fill, stroke=stroke, stroke_width=w, stroke_linejoin='round')


def arrow(x, y, u, v):
    a = np.array([u, v], float)
    d = a - [x, y]
    d /= np.linalg.norm(d)
    b = a - 9*d
    t = 5*np.array([-d[1], d[0]])
    line(x, y, *b, rule, 1.65)
    poly([b+t, a, b-t], rule)


def text(x, y, value, size=17, color=ink, font='Microsoft YaHei', anchor='middle'):
    el = add('text', x=x, y=y, font_family=font, font_size=size, fill=color, text_anchor=anchor)
    el.text = value
    return el


def node(x, y, color, r=13):
    add('circle', cx=x, cy=y, r=r, fill=color, stroke='#42474a', stroke_width=1.45)


def vector(x, y, color, w=85):
    rect(x, y-10, w, 20, color, gray, 1.1)
    for k in range(1, 5):
        line(x+k*w/5, y-10, x+k*w/5, y+10, '#798487', .8)


def cube(x, y):
    w, h, d = 90, 100, 23
    poly([(x,y),(x+d,y-d),(x+w+d,y-d),(x+w,y)], '#f3f3f3', gray)
    for k, color in enumerate([blue, yellow, peach, green, '#ededed']):
        a = y + k*20
        rect(x, a, w, 20, color, '#919796', .8)
        poly([(x+w,a),(x+w+d,a-d),(x+w+d,a+20-d),(x+w,a+20)], color, '#919796', .8)
    for k in range(1, 5):
        t = x+w*k/5
        line(t,y,t,y+h,'#969fa0',.75)
        line(t,y,t+d,y-d,'#969fa0',.75)
    for t in (d/3, 2*d/3):
        line(x+t,y-t,x+w+t,y-t,'#969fa0',.75)
        line(x+w+t,y-t,x+w+t,y+h-t,'#969fa0',.75)
    poly([(x,y),(x+d,y-d),(x+w+d,y-d),(x+w+d,y+h-d),(x+w,y+h),(x,y+h)],'none',ink,1.25)
    line(x,y,x+w,y,ink)
    line(x+w,y,x+w,y+h,ink)
    line(x+w,y,x+w+d,y-d,ink)


def floor():
    case = next(p for p in read(D/'manifest.json')['samples'] if p['sample_id']=='02')
    rooms = read(ROOT/case['files']['annotation']['path'])['spaces']
    coords = np.vstack([r['polygon_px'] for r in rooms])
    scale = min(150/np.ptp(coords[:,0]), 156/np.ptp(coords[:,1]))
    center = (coords.max(0)+coords.min(0))/2
    colors = {'corridor':'#fcf4cb','consultation':'#d7effc','treatment':'#fae8da',
              'hall':'#ede8fa','vertical_core':'#dfefdf','toilet':'#d9efeb'}
    for r in sorted(rooms, key=lambda r:-r.get('area_ratio',0)):
        pts = (np.array(r['polygon_px'])-center)*scale + [84,134]
        color = {'S060':blue,'S256':yellow}.get(r['id'], colors.get(r['type'],'#f3eff8'))
        poly(pts,color,'#798b99',.54).set('id','room-'+r['id'])


rect(0,0,1440,360,'white')
group('training-plan')
text(84,29,'训练集标注案例',19)
floor()
text(84,240,'首层平面（02）',16)
arrow(164,134,193,134)
group('semantic-features')
text(251,29,'空间语义矩阵',19)
text(251,55,'初始特征示意',15,gray)
cube(196,93)
text(251,240,'X  (N × 74)',21,ink,'Times New Roman')
group('unordered-pair')
text(395,29,'无序空间对',19)
for j, (name,color) in enumerate([('诊室',blue),('通道',yellow)]):
    y = 103+j*64
    if j == 0:
        arrow(311, y, 340,y)
    else:
        add('path', d='M311 121 H319 Q324 121 324 126 V162 Q324 167 329 167',
            stroke=rule, stroke_width=1.65, fill='none')
        arrow(329,y,341,y)
    vector(348,y,color,88)
    text(392,y-19,name,16)
add('path',d='M440 93 q10 0 10 10 v20 q0 12 10 12 q-10 0 -10 12 v20 q0 10 -10 10',
    fill='none',stroke=gray,stroke_width=1.6)
text(386,218,'用途组合计数',16)
text(386,241,'完整语义组合计数',16)
for x,label,col in [(23,'正例',blue),(119,'负例',peach)]:
    rect(x,271,19,17,col,rule)
    text(x+47,286,label)
text(325,286,'未知关系不参与统计',17,gray)
arrow(463,134,489,134)

group('global')
text(568,29,'全局连通频率',19)
text(568,84,f'{N:,} 对有效样本',17)
for j,(num,col) in enumerate([(P,blue),(N-P,peach)]):
    left = 493 + j*150*P/N
    width = 150*num/N
    rect(left,111,width,46,col,gray)
    text(left+width/2,140,f'{num:,}',18)
    text(left+width/2,182,['正例','负例'][j],16)
text(568,220,f'{base:.3f}',22,teal)
arrow(650,134,678,134)


def heat(p):
    return '#%02x%02x%02x' % tuple(round(a+(b-a)*p)
                                  for a,b in zip((244,248,250),(68,137,164)))


group('use-pair')
text(793,29,'空间用途组合频率',19)
types = [4,36,20,5]
for i,name in enumerate(['诊室','治疗','办公','通道']):
    text(741+i*39,65,name,15)
    text(700,99+i*36,name,15)
    for j,t in enumerate(types):
        rate = smooth(key(types[i],t),base)
        rect(721.5+j*39,75+i*36,39,36,heat(rate),'#ffffff',1.4)
rect(721.5,75,156,144,'none',gray,1)
rect(838.5,75,39,36,'none',accent,3)
rect(721.5,183,39,36,'none',accent,1.6)
for n in range(40):
    rect(745+2.7*n,232,2.8,10,heat(n/39))
text(730,243,'0',15)
text(867,243,'1',15)
line(879,75,924,46,accent,1.2,'5 4')
line(879,111,924,218,accent,1.2,'5 4')
group('exact-pair')
text(1054,29,'完整空间语义组合估计',19)
text(1054,59,f'诊室与通道    618 / 744   →   {pu:.3f}',16,accent)
text(1054,83,'均为已确认的房间与开放空间',15,gray)
for x,label in [(965,'归属 / 分区'),(1052,'正例 / 总数'),(1141,'评分')]:
    text(x,109,label,15,gray)
for j, pair in enumerate(examples):
    y = 136+32*j
    pos,total = stats[key(*map(signature,pair))]
    rate = score(*pair)
    text(965,y,['门诊 Z02','急诊 Z06','医技 Z03'][j],16)
    text(1052,y,f'{pos}/{total}',16)
    rect(1102,y-16,78,21,'#eff3f5')
    rect(1102,y-16,78*rate,21,blue)
    text(1141,y,f'{rate:.3f}',16)
text(1054,235,'样本越少，上级频率权重越大',16,gray)


def symbol(x, y, name, sub='', plus=False, hat=False):
    el = text(x,y,name,23,ink,'Times New Roman')
    el.set('font-style','italic')
    if sub:
        el = text(x+8,y+5,sub,15,ink,'Times New Roman','start')
        if sub != '0':
            el.set('font-style','italic')
    if plus:
        text(x+14,y-8,'+',16,ink,'Times New Roman')
    if hat:
        line(x-3,y-13,x+1,y-16,ink,1.25)
        line(x+1,y-16,x+5,y-13,ink,1.25)


def formula(x, sub, parent):
    global_rate = sub == '0'
    hat = sub == 'ij'
    width = 86 if global_rate else 111
    symbol(x-width/2-22,288,'p',sub,hat=hat)
    text(x-width/2+9,288,'=',22,ink,'Times New Roman')
    x += 29
    line(x-width/2,281,x+width/2,281,ink)
    if global_rate:
        symbol(x-27,274,'N',plus=True)
        text(x+16,274,'+ 1',22,ink,'Times New Roman')
        symbol(x-21,303,'N')
        text(x+12,303,'+ 2',22,ink,'Times New Roman')
    else:
        index = 's' if hat else 'u'
        symbol(x-41,274,'n',index,True)
        text(x-7,274,'+',22,ink,'Times New Roman')
        symbol(x+12,274,'λ')
        symbol(x+26,274,'p',parent)
        symbol(x-27,303,'n',index)
        text(x+3,303,'+',22,ink,'Times New Roman')
        symbol(x+24,303,'λ')


group('hierarchical-smoothing')
formula(565,'0','')
formula(789,'u','0')
formula(1054,'ij','u')
arrow(654,281,695,281)
arrow(883,281,942,281)
group('new-pair')
text(1318,29,'待预测空间对（09）',19)
for x,name,col in [(1256,'诊室',blue),(1381,'通道',yellow)]:
    text(x,67,name,17)
    node(x,92,col)
    vector(x-45,129,col,90)
text(1318,167,'仅输入 74 维语义向量',16)
arrow(1318,180,1318,207)
text(1318,226,'按用途和完整语义查表',17)
arrow(1186,225,1221,225)
group('candidate-link')
line(1247,282,1389,282,ink,1.8)
node(1247,282,blue,17)
node(1389,282,yellow,17)
symbol(1277,261,'p','ij',hat=True)
text(1337,261,f'= {score(*target):.3f}',22,ink,'Times New Roman')
text(1318,315,'候选连通关系',16)
group('captions')
for x,title in [(235,'(a) 空间语义组合统计'),(831,'(b) 分层平滑估计'),(1318,'(c) 空间连通关系预测')]:
    text(x,348,title,21)

ET.indent(svg)
path = OUT/(TITLE+'.svg')
ET.ElementTree(svg).write(path,encoding='utf-8',xml_declaration=True)
ET.parse(path)
data = resvg_py.svg_to_bytes(svg_path=str(path),dpi=600,width=4252)
img = Image.open(BytesIO(data)).convert('RGB')
assert img.size == (4252,1063), img.size
img.save(path.with_suffix('.png'),dpi=(600,600))
print('global, use, exact:',base,pu,score(*target))
