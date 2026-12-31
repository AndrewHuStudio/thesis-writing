"""Read local, text-layer PDF commissions in page order. Drawings are not surveys."""
from collections import Counter
from io import BytesIO
import re

from infrastructure.data import Denied, require


def _cell(value):
    # Undo typographic line wrapping, keeping word breaks in Latin text.
    return re.sub(r'(?<=[A-Za-z])\n(?=[A-Za-z])', ' ', (value or '').strip()).replace('\n', '')


def _rows(page):
    tables = [t for t in page.find_tables() if len(t.rows) >= 2 and len(t.columns) >= 2]
    blocks = []
    for table in tables:
        rows = table.extract()
        require(all(cell is not None for row in rows for cell in row), 'pdf_table_review_required')
        lines = ['\t'.join(_cell(cell) for cell in row) for row in rows]
        blocks.append(dict(top=table.bbox[1], x0=table.bbox[0], text='\n'.join(lines), table=True))

    def outside(obj):
        if obj['object_type'] != 'char':
            return False
        x = (obj['x0'] + obj['x1']) / 2
        y = (obj['top'] + obj['bottom']) / 2
        return not any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in (t.bbox for t in tables))

    body = page.filter(outside)
    blocks.extend(body.extract_text_lines(return_chars=False))
    return sorted(blocks, key=lambda row: (row['top'], row['x0']))


def _margin(line, height):
    if line.get('table') or (line['top'] > 0.06 * height and line['bottom'] < 0.94 * height):
        return None
    return re.sub(r'第\s*\d+\s*页$', '第 # 页', line['text'])


def _paragraphs(lines, height, width, repeated):
    previous = None
    for line in lines:
        text = line['text']
        margin = _margin(line, height)
        if margin and repeated[margin] > 1:
            continue
        if previous is not None:
            if (not line.get('table') and not previous.get('table') and previous['x1'] >= width * .83
                    and abs(previous['x0'] - line['x0']) <= 4
                    and line['top'] - previous['bottom'] <= previous['bottom'] - previous['top']
                    and not previous['text'].endswith(('。', '！', '？', '；', '：'))):
                text = _cell(previous['text'] + '\n' + text)
            else:
                yield previous['text']
        previous = dict(line, text=text)
    if previous is not None:
        yield previous['text']


def transcription(raw):
    require(raw.startswith(b'%PDF-') and b'%%EOF' in raw[-1024:], 'invalid_source')
    try:
        import pdfplumber
    except ImportError as error:
        raise Denied('pdf_reader_missing') from error

    pages = []
    repeated = Counter()
    count = 0
    body = False
    try:
        with pdfplumber.open(BytesIO(raw)) as doc:
            require(0 < len(doc.pages) <= 128 and not doc.doc.encryption, 'invalid_source')
            for page in doc.pages:
                count += len(page.chars)
                require(count <= 200_000, 'invalid_source')
                labels = ''.join(c['text'] for c in page.chars)
                require(labels.strip() and '(cid:' not in labels and '\ufffd' not in labels, 'pdf_text_required')
                # A vector site sheet can have thousands of crossing lines. Do not
                # interpret its dimension strings as commission table entries.
                if (len(page.edges) > 1000 and re.search('总平面|总图|用地条件图', labels)
                        and re.search('图号|比例尺|图例', labels)):
                    pages.append((page.page_number, None, page.height, page.width))
                else:
                    require(len(page.edges) <= 5000, 'pdf_table_review_required')
                    rows = _rows(page)
                    repeated.update({_margin(row, page.height) for row in rows})
                    pages.append((page.page_number, rows, page.height, page.width))
                page.close()
    except Denied:
        raise
    except Exception as error:
        # Parser-specific exceptions may include private text or object contents.
        raise Denied('invalid_source') from error
    parts = []
    for number, rows, height, width in pages:
        if rows is None:
            parts.append(f'〔PDF 第 {number} 页为附图，图面另核〕')
            continue
        text = '\n'.join(_paragraphs(rows, height, width, repeated))
        require(text.strip(), 'pdf_text_required')
        body = True
        parts.append(f'〔PDF 第 {number} 页〕\n{text}')
    require(body, 'pdf_brief_required')
    return '\n'.join(parts).encode('utf-8')
