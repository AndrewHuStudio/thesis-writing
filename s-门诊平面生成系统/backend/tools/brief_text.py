from pathlib import Path

from domain.inputs import DesignError


def read_brief(path):
    if path is None:
        return ""
    path = Path(path)
    if path.suffix.lower() == ".docx":
        from docx import Document
        document = Document(path)
        rows = [" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows]
        text = "\n".join([paragraph.text for paragraph in document.paragraphs] + rows)
    elif path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    elif path.suffix.lower() == ".txt":
        text = path.read_text(encoding="utf-8-sig")
    elif path.suffix.lower() in {".xlsx", ".pptx"}:
        from tools.attachment_content import office_lines
        lines, length = [], 0
        for line in office_lines(path):
            length += len(line) + bool(lines)
            if length > 16000:
                raise DesignError("The demo accepts up to 16,000 characters of brief text; provide an excerpt")
            lines.append(line)
        text = "\n".join(lines)
    else:
        raise DesignError("Supported brief formats are DOCX, text-layer PDF, PPTX, XLSX, and TXT")
    if not text.strip():
        raise DesignError("No brief text was extracted; choose a document with readable text or supply a TXT transcription")
    if len(text) > 16000:
        raise DesignError("The demo accepts up to 16,000 characters of brief text; provide an excerpt")
    return text.strip()
