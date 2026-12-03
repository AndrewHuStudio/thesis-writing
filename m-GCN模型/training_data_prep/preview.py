"""Show explicit outer boundary, exclusions and uncertain areas over source."""
import argparse
import json
import os
from functools import lru_cache
from os import environ
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from shapely.geometry import shape

from geometry import polygons
from build import OUT, AUDIT
from calibration import ROOT, read, sha, output_directory

@lru_cache(maxsize=None)
def font(size):
    candidates = [environ.get('PLAN_PREVIEW_FONT'), 'msyh.ttc',
                  '/System/Library/Fonts/STHeiti Light.ttc',
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    for name in filter(None, candidates):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise ValueError('Set PLAN_PREVIEW_FONT to a Chinese TrueType/OpenType font')


def draw_boundary(record, out=OUT):
    image = Image.open(ROOT / record['source_image']).convert('RGBA')
    scale = min(1, 1800/max(image.size))
    image = image.resize((round(image.width*scale), round(image.height*scale)))
    overlay = Image.new('RGBA', image.size)
    draw = ImageDraw.Draw(overlay)
    data = json.loads((ROOT / record['source_annotation']).read_text(encoding='utf-8'))
    uncertain = set(record['uncertain_space_ids'])
    for region in record.get('unallocated_inner_regions', []):
        draw.polygon([(x*scale,y*scale) for x,y in region['polygon_px']], fill=(250,180,0,65))
    for s in data['spaces']:
        if s['id'] in record.get('space_overrides', {}):
            pts = [(x*scale,y*scale) for x,y in s['polygon_px']]
            draw.polygon(pts, fill=(10,190,80,75), outline=(0,125,50,255), width=2)
            draw.text(pts[0],s['id']+' 大厅',font=font(14),fill=(0,100,30,255))
        if s['id'] in uncertain:
            draw.polygon([(x*scale,y*scale) for x,y in s['polygon_px']], fill=(250,150,20,100))
    for p in polygons(shape(record['geometry'])):
        draw.line([(x*scale,y*scale) for x,y in p.exterior.coords], fill=(220,0,140,255), width=4)
        for hole in p.interiors:
            pts = [(x*scale,y*scale) for x,y in hole.coords]
            draw.polygon(pts, fill=(0,170,240,65))
            draw.line(pts, fill=(0,125,210,255), width=3)
    image = Image.alpha_composite(image, overlay).convert('RGB')
    canvas = Image.new('RGB', (image.width, image.height+80), 'white')
    canvas.paste(image, (0,80))
    draw = ImageDraw.Draw(canvas)
    draw.text((10,5), record['plan'], fill='black',font=font(23))
    draw.text((10,38), f"紫=概念外壳 蓝=明确排除 橙=范围不确定 | 部件{record['components']} 孔洞{record['holes']}", fill='#333333',font=font(19))
    canvas.save(out / '边界预览' / (record['plan'] + '.png'))
    return canvas


def make_crops(out=OUT):
    flags = json.loads((AUDIT/'组合名称复核_28项.json').read_text(encoding='utf-8'))
    cards = []
    for flag in flags:
        record = json.loads((out/'边界记录'/(flag['plan']+'.json')).read_text(encoding='utf-8'))
        data = json.loads((ROOT / record['source_annotation']).read_text(encoding='utf-8'))
        s = next(s for s in data['spaces'] if s['id']==flag['id'])
        pts = s['polygon_px']
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        pad = max(max(xs)-min(xs),max(ys)-min(ys))*.3+25
        box = [max(0,min(xs)-pad),max(0,min(ys)-pad),min(data['image']['width'],max(xs)+pad),min(data['image']['height'],max(ys)+pad)]
        source = Image.open(ROOT / record['source_image']).convert('RGB')
        crop = source.crop(tuple(round(x) for x in box))
        k = min(530/crop.width,410/crop.height)
        crop = crop.resize((round(crop.width*k),round(crop.height*k)))
        d = ImageDraw.Draw(crop)
        q = [((x-box[0])*k,(y-box[1])*k) for x,y in pts]
        d.line(q+[q[0]],fill='#006aff',width=3)
        card = Image.new('RGB',(550,490),'white')
        card.paste(crop,((550-crop.width)//2,75))
        d = ImageDraw.Draw(card)
        d.text((8,5),flag['plan'][:2]+' '+flag['id'],font=font(23),fill='black')
        d.text((8,36),flag['name'],font=font(21),fill='black')
        card.save(out/'边界预览'/f"组合_{flag['plan'][:2]}_{flag['id']}.png")
        cards.append(card)
    for start in range(0,len(cards),6):
        sheet = Image.new('RGB',(1650,980),'#dddddd')
        for i,card in enumerate(cards[start:start+6]):sheet.paste(card,((i%3)*550,(i//3)*490))
        sheet.save(out/'边界预览'/f'组合复核_{start//6+1}.png')


def main(out=OUT):
    out = output_directory(out)
    (out / '边界预览').mkdir(parents=True, exist_ok=True)
    records = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((out/'边界记录').glob('*.json'))]
    for start in range(0,len(records),6):
        sheet = Image.new('RGB',(2100,1320),'#e5e7eb')
        batch=records[start:start+6]
        for i,r in enumerate(batch):
            card=ImageOps.contain(draw_boundary(r, out),(690,640))
            sheet.paste(card,((i%3)*700+(700-card.width)//2,(i//3)*660+10))
        sheet.save(out/'边界预览'/f"边界总览_{batch[0]['plan'][:2]}-{batch[-1]['plan'][:2]}.png")
    make_crops(out)
    print('boundary previews:',len(records))



def metric_figure(row, sample, target):
    source = Image.open(ROOT / row['base_image']).convert('RGB')
    spaces = {s['id']: s for s in read(ROOT / row['annotation'])['spaces']}
    candidates = [i for i, valid in enumerate(sample['masks']['known_single_room']) if valid]
    if not candidates:
        candidates = [i for i, valid in enumerate(sample['masks']['area_m2']) if valid]
    i = next((i for i in candidates if sample['metadata'][i]['type'] == 'consultation'), candidates[0])
    room = spaces[sample['node_ids'][i]]
    polygon = [tuple(p) for p in room['polygon_px']]
    scale = row['meters_per_pixel']
    meters = sample['targets']['area_m2'][i]
    steps = row['measurements']
    width, top = 1440, 675
    bg = Image.new('RGB', (width, top + len(steps)*178 + 20), 'white')
    pen = ImageDraw.Draw(bg)
    blue, orange, green = '#174b85', '#b5410b', '#00735c'
    pen.text((24, 14), row['plan_id'].replace('_', '  '), font=font(30), fill='#182a37')
    pen.text((24, 62), f"标注底图 {source.width} × {source.height} px    |    左上角为原点，向右、向下为正    |    {scale:.6f} m/px",
             font=font(19), fill=blue)

    def paste_panel(box, at, limits, enlarge=False):
        crop = source.crop(box)
        k = min(limits[0]/crop.width, limits[1]/crop.height)
        if not enlarge:
            k = min(k, 1.)
        size = (max(1, round(crop.width*k)), max(1, round(crop.height*k)))
        panel = crop.resize(size, Image.Resampling.LANCZOS)
        bg.paste(panel, at)
        return lambda p: (at[0]+(p[0]-box[0])*size[0]/crop.width, at[1]+(p[1]-box[1])*size[1]/crop.height)

    full = paste_panel((0, 0, *source.size), (24, 118), (875, 500))
    pen.line([full(p) for p in polygon+[polygon[0]]], fill=green, width=4)
    for j in reversed(range(len(steps))):
        m = steps[j]
        a,b = [full(p) for p in m['endpoints_px']]
        color = orange if j == 0 else blue
        pen.line((a,b), fill=color, width=2)
        for x,y in (a,b):
            pen.ellipse((x-4,y-4,x+4,y+4), outline=color, width=2)
    pen.text((24,627), '橙色为主标定段，蓝色为复核段，绿色为示例房间。', font=font(18), fill='#263745')

    xs, ys = zip(*polygon)
    pad = max(20, int(max(max(xs)-min(xs), max(ys)-min(ys))*.32))
    box = (max(0,int(min(xs))-pad), max(0,int(min(ys))-pad),
           min(source.width,int(max(xs))+pad+1), min(source.height,int(max(ys))+pad+1))
    pen.text((925,111), f"{room['id']}  {sample['metadata'][i]['name']}", font=font(22), fill=green)
    local = paste_panel(box, (925,161), (480,295), enlarge=True)
    pen.line([local(p) for p in polygon+[polygon[0]]], fill=green, width=4)
    pen.text((925,482), f'标注多边形面积  {meters / scale**2:,.2f} px²', font=font(18), fill='#263745')
    pen.text((925,520), f'{meters / scale**2:,.2f} × {scale:.6f}²', font=font(20), fill='#263745')
    pen.text((925,560), f'≈ {meters:.2f} m²', font=font(30), fill=green)
    for j, m in enumerate(steps):
        y = top+j*178
        a,b = m['endpoints_px']
        color = orange if j == 0 else blue
        pen.line((24,y-6,width-24,y-6), fill='#ccd5dc', width=1)
        pen.text((24,y), f"{'主标定' if j == 0 else '复核'}    {m['basis']}", font=font(20), fill=color)
        pen.text((24,y+32), f"{tuple(a)} → {tuple(b)} px     {m['meters']:g} m / {m['pixels']:.2f} px = {m['meters']/m['pixels']:.6f} m/px",
                 font=font(17), fill='#263745')
        # Show original printed labels without covering them with measurement lines.
        box = (max(0, int(min(a[0], b[0]))-38), max(0, int(min(a[1], b[1]))-66),
               min(source.width, int(max(a[0], b[0]))+39), min(source.height, int(max(a[1], b[1]))+67))
        if abs(b[1]-a[1]) > abs(b[0]-a[0]):
            box = (max(0, int(min(a[0],b[0]))-66), max(0, int(min(a[1],b[1]))-38),
                   min(source.width, int(max(a[0],b[0]))+67), min(source.height, int(max(a[1],b[1]))+39))
        crop = source.crop(box)
        if abs(b[1]-a[1]) > abs(b[0]-a[0]):
            crop = crop.transpose(Image.Transpose.ROTATE_90)
        crop.thumbnail((width-48,101),Image.Resampling.LANCZOS)
        bg.paste(crop,(24,y+63))
    bg.save(target)


def metric_previews(out):
    out = output_directory(out)
    manifest = read(out / 'manifest.json')
    if manifest['calibration_sha256'] != sha(out / 'calibration.json'):
        raise ValueError('Rebuild the samples after editing calibration.json')
    rows = read(out / 'calibration.json')
    entries = {e['plan_id']: e for e in manifest['plans']}
    evidence_dir = out / '标定证据'
    evidence_dir.mkdir(exist_ok=True)
    lines = ['# 53 张医院平面图米制核查表', '',
             '每行对应一张标注底图。复核差为复核段相对主标定段的尺度差；多段时列出绝对值最大的一项。'
             '原图路径、SHA-256、每段两端原始像素坐标、米数、像素距离及全部有符号差值见 [逐图台账](calibration.json)。', '',
             '| 编号及项目 | 状态 | 底图 px | 主标定 m/px | 最大复核差 | 可用面积节点 | 依据或需补资料 |',
             '|---|---|---:|---:|---:|---:|---|']
    for row in rows:
        entry = entries[row['plan_id']]
        scope = row['requested_evidence']
        name = row['plan_id'].replace('_',' ',1)
        figure = evidence_dir / (row['plan_id'][:2]+'.png')
        if row['status'] == '已标定':
            metric_figure(row, read(out / entry['sample']), figure)
            name = f'[{name}](标定证据/{figure.name})'
            scope = row['measurements'][0]['basis'] + '。' + row['review_note']
        else:
            figure.unlink(missing_ok=True)
            scope = row['review_note'] + ' ' + scope
        diffs = row['check_difference_percent']
        difference = f"{max(diffs,key=abs):+.2f}%" if diffs else '—'
        scale = row['meters_per_pixel']
        value = f'{scale:.7f}' if scale is not None else '—'
        w,h = row['size_px']
        lines.append(f"| {name} | {row['status']} | {w}×{h} | {value} | {difference} | {entry['area_m2_available']} | {scope} |")
    (out / '逐图核查表.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    missing = ['# 补资料清单', '',
               '请保留项目名、楼层、单位、两个端点及其附近轴号。若为照片，优先提供同层矢量 PDF、米制 CAD 或平扫原页。']
    for status in ('待复核', '缺少依据'):
        selected = [r for r in rows if r['status'] == status]
        missing.extend(['', f'## {status}（{len(selected)} 张）', '',
                        '| 编号及项目 | 当前可见依据 | 请补哪份资料 |', '|---|---|---|'])
        for row in selected:
            plan = row['plan_id']
            source = Path(os.path.relpath(ROOT / row['original'], out)).as_posix()
            missing.append(f"| [{plan}](<{source}>) | {row['review_note']} | {row['requested_evidence']} |")
    (out / '补资料清单.md').write_text('\n'.join(missing)+'\n', encoding='utf-8')
    print(f'{len(rows)} reviewed plans, {sum(e["metric_scale_known"] for e in entries.values())} metric previews')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--metric', action='store_true')
    parser.add_argument('--output', type=Path, default=OUT)
    args = parser.parse_args()
    if args.metric:
        metric_previews(args.output)
    else:
        main(args.output)
