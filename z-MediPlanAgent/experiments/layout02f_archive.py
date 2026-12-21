"""Check publication files and make a local evidence archive, excluding databases."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from html import escape
import json
import re
import struct
import xml.etree.ElementTree as xml

import pymupdf

BASE = Path(__file__).resolve().parents[1]
REPORT = "Layout02F多尺度多形态门诊平面生成与稳定性验证实验报告.md"


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def index(root):
    pages = read(root/"sheets.json")
    plans = [r for r in pages if r["kind"]=="plan"]
    html = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Layout 02F 研究记录</title>',
            '<style>body{font:16px/1.7 "Microsoft YaHei";color:#12313e;max-width:1150px;margin:3em auto}',
            'a{color:#066660;padding:4px}img{width:100%}table{border-collapse:collapse;width:100%}',
            'th,td{border-bottom:1px solid #c9dcd9;text-align:left;padding:7px}th{background:#f2f5f4}',
            '</style><h1>Layout 02F　门诊平面实验</h1>',
            '<p>图纸基于结构化开口。试排和几何检查均不能证明规范合规。复验使用 2027 至 2031 五个种子。</p>']
    for name in ["同尺度比较.pdf","Layout02F.pdf","固定复验.pdf","场地试验.pdf","历史对照.pdf","trials.csv",
                 "verification.json","专业资料与使用边界.md"]:
        html.append(f'<a href="{name}">{escape(name)}</a>')
    for n in [23,63,154]:
        html.append(f'<a href="compare-{n}.pdf"><img src="compare-{n}.png" alt="{n} 实例对照"></a>')
    for phase,label in [("pilot","组织探索"),("main","五次复验"),("site","场地扰动"),
                        ("control","历史及移门对照"),("repeat","原种子重跑")]:
        html.append(f'<h2>{label}</h2><table><tr><th>规模</th><th>组织</th><th>记录</th>'
                    '<th>图纸</th><th>测量及执行回执</th></tr>')
        rows = sorted([r for r in plans if r["phase"]==phase],key=lambda t:(t["n"],t["mode"],t["file"]))
        for r in rows:
            path = Path(r["file"]).parent.as_posix()
            html.append(f'<tr><td>{r["n"]}</td><td>{r["mode"]}</td><td>{path.split("/")[-1]}</td><td>')
            for ext in ["pdf","png","svg"]:
                html.append(f'<a href="{path}/plan.{ext}">{ext.upper()}</a>')
            html.append("</td><td>")
            for f,label in [("floor_layout","几何"),("audit","02A"),("usage","试排"),("land","用地"),
                            ("routes","路径"),("result","回执")]:
                html.append(f'<a href="{path}/{f}.json">{label}</a>')
            html.append("</td></tr>")
        html.append("</table>")
    html.append('<h2>未落位</h2>')
    for file in root.glob("*/site/*/*/result.json"):
        if read(file)["status"]=="no_siting":
            path = file.relative_to(root).as_posix()
            html.append(f'<a href="{path}">{path}</a>')
    (root/"index.html").write_text("".join(html)+"</html>",encoding="utf-8")


def publication(root):
    index(root)
    sheets = read(root/"sheets.json")
    assert len(sheets)==173
    checks = Counter()
    for entry in [r["file"] for r in sheets]+[f"compare-{i}.svg" for i in (23,63,154)]:
        svg = root/entry
        xml.parse(svg)
        with svg.with_suffix(".png").open("rb") as f:
            header = f.read(24)
        assert header[1:4]==b"PNG"
        w,h = struct.unpack(">II",header[16:24])
        assert w>3500 and h>2400
        with pymupdf.open(svg.with_suffix(".pdf")) as doc:
            assert len(doc)==1 and "02F" in doc[0].get_text()
        checks["individual"] += 1
    for title,count in [("同尺度比较",3),("Layout02F",40),("历史对照",12),("场地试验",7),("固定复验",95)]:
        with pymupdf.open(root/(title+".pdf")) as doc:
            assert len(doc)==count
            for p in doc:
                assert "02F" in p.get_text()
                assert abs(p.rect.width-420*72/25.4)<1 and abs(p.rect.height-297*72/25.4)<1
                assert min(p.get_pixmap(matrix=pymupdf.Matrix(.2,.2)).samples)<90
                checks[title] += 1
    (root/"publication.json").write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding="utf-8")
    print(checks,flush=True)


def bundle(root):
    sources = sorted((BASE/"experiments").glob("layout02f*.py"))+[BASE/"tests/test_layout02f.py"]
    sizes = {p.name:len(p.read_text(encoding="utf-8").splitlines()) for p in sources}
    assert max(sizes.values())<600
    print(sizes)
    report = BASE/"../docs/layout"/REPORT
    for url in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding="utf-8")):
        if not url.startswith("https://") and not url.endswith(("/manifest.json","/Layout02F-evidence.zip")):
            assert (report.parent/url.split("#")[0]).exists(),url
    target = root/"Layout02F-evidence.zip"
    files = [p for p in root.rglob("*") if p.is_file() and p!=target and p.name!="manifest.json"]
    assert all(p.suffix in {".log",".csv",".json",".html",".svg",".md",".pdf",".png"} for p in files)
    entries = {p.relative_to(BASE).as_posix():p for p in files+sources}
    entries["docs/"+REPORT] = report
    digest = {k:sha256(v.read_bytes()).hexdigest() for k,v in sorted(entries.items())}
    path = root/"manifest.json"
    path.write_text(json.dumps(dict(baseline="1b65815d",lines=sizes,sha256=digest),
                               ensure_ascii=False,indent=2),encoding="utf-8")
    with ZipFile(target,"w",ZIP_DEFLATED,compresslevel=4) as z:
        z.write(path,path.relative_to(BASE).as_posix())
        for name,file in entries.items():
            z.write(file,name)
    with ZipFile(target) as z:
        assert z.testzip() is None
        assert all(sha256(z.read(k)).hexdigest()==v for k,v in digest.items())
        print(len(z.namelist()),target.stat().st_size,sha256(target.read_bytes()).hexdigest())


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--pack",action="store_true")
    args = parser.parse_args()
    action = bundle if args.pack else publication
    action(args.root.resolve())
