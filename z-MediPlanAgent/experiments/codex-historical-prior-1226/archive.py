"""Export only primary, independently rechecked coordinates. The day/batch is reserved manually."""
import json
from pathlib import Path

from reportlab.lib.pagesizes import A3
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas


HERE = Path(__file__).resolve().parent
DATA = HERE/"geometry"
FOLDER = HERE.parents[2]/"docs/平面生成/2026-12-26/01-历史先验与自由构形对照"


def export():
    rows = json.loads((DATA/"assessment.json").read_bytes())["verified"]
    if [r["image"] for r in rows] != ["A-17.png","A-3045.png","C-19.png"]:
        raise ValueError("New batch needs a new archive")
    path = FOLDER/"测试平面图.pdf"
    if path.exists():
        raise FileExistsError(path)
    doc = Canvas(str(path), pagesize=A3, pageCompression=True, invariant=True)
    doc.setTitle("历史先验与自由构形对照 · 16 室局部离线复核")
    doc.setAuthor("MediPlan 研究记录")
    for row in rows:
        if row["access"]["issues"] or row["openings"] != row["verified_openings"]:
            raise ValueError(row["label"])
        img = ImageReader(str(DATA/row["image"]))
        w,h = img.getSize()
        scale = A3[0]/max(w,h)
        page = (w*scale,h*scale)
        doc.setPageSize(page)
        doc.drawImage(img,0,0,*page)
        doc.showPage()
    doc.save()
    print(path)


if __name__ == "__main__":
    export()
