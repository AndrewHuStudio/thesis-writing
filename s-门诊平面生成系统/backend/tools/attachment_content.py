"""Local attachment previews and text extraction for spreadsheets and presentations."""

from base64 import b64encode
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from zipfile import BadZipFile, ZipFile


@contextmanager
def visible_sheets(path):
    from openpyxl import load_workbook
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        yield (sheet for sheet in workbook.worksheets if sheet.sheet_state == "visible")
    finally:
        workbook.close()


def slide_lines(shapes):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from slide_lines(shape.shapes)
        elif shape.has_text_frame:
            yield from shape.text.splitlines()
        elif shape.has_table:
            for row in shape.table.rows:
                yield " | ".join(cell.text for cell in row.cells)


def office_lines(path):
    if path.suffix.lower() == ".xlsx":
        with visible_sheets(path) as sheets:
            for sheet in sheets:
                has_rows = False
                for row in sheet.iter_rows(values_only=True):
                    cells = ["" if cell is None else str(cell) for cell in row]
                    if not any(cells):
                        continue
                    if not has_rows:
                        yield sheet.title
                        has_rows = True
                    while cells[-1] == "":
                        cells.pop()
                    yield " | ".join(cells)
    else:
        from pptx import Presentation
        for index, slide in enumerate(Presentation(path).slides, 1):
            lines = (line.strip() for line in slide_lines(slide.shapes) if line.strip())
            first = next(lines, None)
            if first is not None:
                yield f"第 {index} 页"
                yield first
                yield from lines


def brief_lines(lines):
    return list(islice((" ".join(line.split())[:100] for line in lines if line.strip()), 6))


def embedded_thumbnail(path):
    with ZipFile(path) as package:
        for member in ("docProps/thumbnail.jpeg", "docProps/thumbnail.png"):
            try:
                info = package.getinfo(member)
            except KeyError:
                continue
            if info.file_size <= 2 * 1024 * 1024:
                return b64encode(package.read(info)).decode("ascii")
    return None


def attachment_preview(value):
    if not isinstance(value, str) or not value.strip():
        return {}
    path = Path(value)
    try:
        return preview_content(path)
    except (OSError, ValueError, RuntimeError, BadZipFile):
        return {}


def preview_content(path):
    extension = path.suffix.lower()
    if extension == ".pdf":
        import pymupdf
        with pymupdf.open(path) as document:
            if document.needs_pass or not document.page_count:
                return {}
            page = document[0]
            scale = 360 / max(page.rect.width, page.rect.height, 1)
            bitmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return {"image": b64encode(bitmap.tobytes("png")).decode("ascii")}
    if extension == ".docx":
        from docx import Document
        document = Document(path)
        return {"lines": brief_lines(
            [paragraph.text for paragraph in document.paragraphs[:40]] +
            [" | ".join(cell.text for cell in row.cells) for table in document.tables[:1] for row in table.rows[:4]])}
    if extension == ".pptx":
        from pptx import Presentation
        slides = Presentation(path).slides
        if not len(slides):
            return {}
        lines = brief_lines(slide_lines(slides[0].shapes))
        if lines:
            return {"lines": lines}
        image = embedded_thumbnail(path)
        return {"image": image} if image else {}
    if extension == ".xlsx":
        with visible_sheets(path) as sheets:
            sheet = next(sheets, None)
            if sheet is None:
                return {}
            rows = [["" if cell is None else str(cell)[:32] for cell in row]
                    for row in sheet.iter_rows(max_row=4, max_col=3, values_only=True)]
            return {"title": sheet.title, "rows": rows} if any(any(row) for row in rows) else {}
    if extension == ".txt":
        with path.open(encoding="utf-8-sig") as file:
            return {"lines": brief_lines(file.read(4096).splitlines())}
    return {}
