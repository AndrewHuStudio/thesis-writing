"""Use the local headless print engine to export A3 PDFs and PNGs."""
from argparse import ArgumentParser
from pathlib import Path
import json
import pymupdf
from playwright.sync_api import sync_playwright


def render(root,preview=False,compare=False):
    if compare:
        index = [dict(file=f"compare-{n}.svg",phase="compare") for n in (23,63,154)]
    elif preview:
        index = [dict(file=p.relative_to(root).as_posix()) for p in sorted(root.glob("*/pilot/*/*/*.svg"))]
    else:
        index = json.loads((root/"sheets.json").read_text(encoding="utf-8"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge",headless=True)
        page = browser.new_page()
        for rec in index:
            svg = root/rec["file"]
            pdf = svg.with_suffix(".pdf")
            png = svg.with_suffix(".png")
            if not preview and png.exists() and pdf.exists() and min(
                    png.stat().st_mtime,pdf.stat().st_mtime)>svg.stat().st_mtime:
                continue
            page.set_content("<style>@page{size:A3 landscape;margin:0}body{margin:0}svg{display:block}</style>"+
                             svg.read_text(encoding="utf-8"))
            page.evaluate("document.fonts.ready")
            page.pdf(path=str(pdf),prefer_css_page_size=True,print_background=True)
            with pymupdf.open(pdf) as doc:
                p = doc[0]
                assert len(doc)==1 and "02F" in p.get_text()
                assert abs(p.rect.width-420*72/25.4)<1 and abs(p.rect.height-297*72/25.4)<1
                p.get_pixmap(matrix=pymupdf.Matrix(3,3)).save(png)
                if preview or compare or rec["phase"]=="pilot":
                    p.get_pixmap().save(svg.with_suffix(".check.png"))
        browser.close()
    if preview:
        return
    if compare:
        with pymupdf.open() as atlas:
            for rec in index:
                with pymupdf.open((root/rec["file"]).with_suffix(".pdf")) as doc:
                    atlas.insert_pdf(doc)
            atlas.save(root/"同尺度比较.pdf",garbage=4,deflate=True)
        return
    order = ["street","lobby","axis","staff","nodes","wings","cross","court"]
    for phase,title in [("pilot","Layout02F"),("control","历史对照"),("site","场地试验"),("main","固定复验")]:
        rows = [r for r in index if r["phase"]==phase]
        rows.sort(key=lambda r:(r["n"],order.index(r["mode"]) if r["mode"] in order else 0,
                                0 if r["kind"]=="plan" else 1 if r["kind"]=="zoom" else 2,r["file"]))
        with pymupdf.open() as atlas:
            toc = []
            for rec in rows:
                with pymupdf.open((root/rec["file"]).with_suffix(".pdf")) as doc:
                    atlas.insert_pdf(doc)
                toc.append([1,rec["file"].replace(".svg",""),len(toc)+1])
            atlas.set_toc(toc)
            atlas.save(root/(title+".pdf"),garbage=4,deflate=True)
            print(phase,len(atlas),flush=True)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--compare",action="store_true")
    args = parser.parse_args()
    render(args.root.resolve(),args.preview,args.compare)
