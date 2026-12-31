"""Extract body text and table rows from Word without opening linked resources."""
from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

from infrastructure.data import Denied, require

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CONTENT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def _part(archive, name, maximum):
    info = archive.getinfo(name)
    require(0 < info.file_size <= maximum and not info.flag_bits & 1
            and info.compress_type in (ZIP_STORED, ZIP_DEFLATED), "invalid_source")
    with archive.open(info) as stream:
        raw = stream.read(maximum + 1)
    require(len(raw) == info.file_size and b"<!DOCTYPE" not in raw and b"\0" not in raw, "invalid_source")
    return ElementTree.fromstring(raw.decode("utf-8-sig"))


def _document(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            names = archive.namelist()
            require(len(names) <= 4096 and len(set(names)) == len(names), "invalid_source")
            types = _part(archive, "[Content_Types].xml", 256_000)
            main = [part.get("ContentType") for part in types.findall(CONTENT + "Override")
                    if part.get("PartName") == "/word/document.xml"]
            require(types.tag == CONTENT + "Types" and main == [MAIN], "invalid_source")
            return _part(archive, "word/document.xml", 4_000_000)
    except (BadZipFile, KeyError, UnicodeError, ElementTree.ParseError, ZlibError, EOFError,
            RuntimeError, ValueError, OSError) as error:
        raise Denied("invalid_source") from error


def _paragraph(node):
    text = []
    for el in node.iter():
        if el.tag == W + "t":
            text.append(el.text or "")
        elif el.tag == W + "tab":
            text.append("\t")
        elif el.tag in (W + "br", W + "cr") and el.get(W + "type", "textWrapping") == "textWrapping":
            text.append("\n")
    return "".join(text)


def _rows(table):
    for row in table.findall(W + "tr"):
        cells = []
        for cell in row.findall(W + "tc"):
            require(cell.find(W + "tbl") is None, "unsupported_word_structure")
            cells.append("\n".join(_paragraph(p) for p in cell.findall(W + "p")))
        yield "\t".join(cells)


def transcription(raw):
    """The signed commission is the UTF-8 text, not the ZIP container or its images."""
    document = _document(raw)
    body = document.find(W + "body")
    require(document.tag == W + "document" and body is not None, "invalid_source")
    # Never guess which version of tracked changes should define the commission.
    unsupported = {W + tag for tag in ("ins", "del", "moveFrom", "moveTo", "altChunk", "sdt", "txbxContent")}
    require(not any(node.tag in unsupported for node in body.iter()), "unsupported_word_structure")
    lines = []
    for block in body:
        if block.tag == W + "p":
            lines.append(_paragraph(block))
        elif block.tag == W + "tbl":
            lines.extend(_rows(block))
        elif block.tag != W + "sectPr":
            raise Denied("unsupported_word_structure")
    return "\n".join(lines).encode("utf-8")
