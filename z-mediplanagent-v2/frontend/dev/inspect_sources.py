"""Inspect temporary local uploads. Only the offline V2 check is available here."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unicodedata import category

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.commission import intake
from app.dxf_source import site_from_dxf
from app.launch import launch
from core.data import Denied, decode, encode, require
from shared.spatial.geometry import twice_area
from shared.spatial.site import check_boundaries, ring


def receipt(state, detail, text=''):
    result = dict(state=state, detail=detail)
    if text:
        clean = ' '.join(text.split())
        result['preview'] = ''.join(c for c in clean[:100] if not category(c).startswith('C'))
    return result


def pdf_text(path):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise Denied('missing_reader') from error

    require(path.stat().st_size <= 32_000_000, 'pdf_limit')
    with path.open('rb') as source:
        require(source.read(5) == b'%PDF-', 'invalid_pdf')
        source.seek(0)
        doc = PdfReader(source)
        require(not doc.is_encrypted, 'encrypted_pdf')
        require(0 < len(doc.pages) <= 100, 'pdf_limit')
        pages = []
        size = 0
        for page in doc.pages:
            text = (page.extract_text() or '').strip()
            size += len(text.encode('utf-8')) + bool(pages)
            require(size <= 200_000, 'pdf_limit')
            pages.append(text)
    return pages


def text_file(directory, name, text):
    path = directory / f'{name}.txt'
    path.write_bytes(text.encode('utf-8'))
    return path


def document(path, role, directory, index):
    suffix = path.suffix.lower()
    if suffix == '.doc':
        return receipt('blocked', '请将旧版 Word 文档另存为 DOCX 再上传'), None
    if suffix == '.pdf':
        pages = pdf_text(path)
        text = '\n'.join(pages)
        detail = f'PDF · {len(pages)} 页 · {len(text):,} 字符'
        if role != 'brief':
            note = '仅作参考，未提取场地几何' if text.strip() else '无可读文字，仅作图纸参考'
            return receipt('reference', f'{detail} · {note}', text), None
        if not all(pages):
            return receipt('blocked', f'{detail} · 有页面无可读文字，请确认后提供文字版或 DOCX'), None
        # Retain the original PDF for the same table and page transcription as direct intake.
        text = intake(path)['project']['commission']
        detail = f'PDF · {len(pages)} 页 · {len(text):,} 字符'
    elif role == 'reference' or suffix in ('.pptx', '.xlsx', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg'):
        return receipt('reference', '仅作参考，未纳入委托核验'), None
    elif role == 'brief' and suffix in ('.docx', '.txt', '.md'):
        text = intake(path)['project']['commission']
        detail = f'{suffix[1:].upper()} · {len(text):,} 字符'
    else:
        return receipt('blocked', '文件格式与所选用途不符，请调整用途'), None
    return receipt('read', detail, text), path


def survey(path, brief):
    if brief:
        payload = intake(brief, path)
        site = payload['project']['layout_site']
    else:
        # A drawing can be inspected without inventing a placeholder commission.
        payload = None
        dxf = path.suffix.lower() == '.dxf'
        require(path.stat().st_size <= (16_000_000 if dxf else 200_000), 'invalid_source')
        site = site_from_dxf(path.read_bytes()) if dxf else decode(path.read_bytes())
        require(site['units'] == 'm', 'invalid_site')
        check_boundaries(site)
    area = abs(twice_area(ring(site['buildable']))) / 2
    value = f'{float(area):,.2f}'.rstrip('0').rstrip('.')
    return receipt('read', f'可建范围 {value} ㎡ · {len(site["entrances"])} 个接驳点'), payload


def offline(payload):
    try:
        report = launch('check', payload)
    except Exception:
        return receipt('blocked', 'V2 未能完成离线核验，请检查资料和运行环境')
    if report.get('status') != 'offline_checked' or report.get('attempts') != 0:
        return receipt('blocked', 'V2 未返回有效的离线核验回执')
    result = dict(project=report['project'], build=report['build'])
    notes = []
    pending = 'layout_site' not in payload['project']
    if pending:
        notes.append('缺少可计算的场地，请补充 DXF 或场地 JSON')
    if report['outbound'].get('reason'):
        notes.append('角色输入预览未通过，请核对正文和披露范围。若原件为 PDF，可改用 DOCX 保留表格结构')
        state = 'pending' if pending else 'blocked'
    else:
        result['roles'] = sorted(report['outbound'])
        state = 'pending' if pending else 'checked'
    requirements = report['requirements']
    if requirements['unresolved'] or requirements['conflicts']:
        notes.append(f"待解析 {requirements['unresolved']} 条，冲突 {requirements['conflicts']} 条")
        if state == 'checked':
            state = 'pending'
    return result | receipt(state, '。'.join(notes) or '已完成委托与场地的离线核验')


def inspect(files, text, directory):
    items = [None] * len(files)
    briefs, sites = [], []
    for index, source in enumerate(files):
        path, role = Path(source['path']), source['role']
        suffix = path.suffix.lower()
        if role == 'site' and suffix in ('.dxf', '.json'):
            sites.append((index, path))
            continue
        try:
            items[index], brief = document(path, role, directory, index)
            if brief:
                briefs.append(brief)
        except Exception as error:
            # Parser messages can contain local paths, document excerpts or object identifiers.
            messages = {
                'missing_reader': '缺少 PDF 读取组件，请安装前端调试依赖',
                'pdf_reader_missing': '缺少 PDF 读取组件，请安装前端调试依赖',
                'encrypted_pdf': 'PDF 已加密，请提供未加密的副本',
                'pdf_limit': '请提供不超过 32 MB、100 页和 200 KB 提取文字的 PDF',
                'unsupported_word_structure': '请接受修订并简化 Word 表格后再上传',
            }
            detail = messages.get(str(error)) if isinstance(error, Denied) else None
            items[index] = receipt('blocked', detail or '无法读取文档，请检查文件格式、编码和完整性')
    if not briefs and text.strip() and not any(f['role'] == 'brief' for f in files):
        briefs.append(text_file(directory, 'message', text))
    primary = briefs[0] if len(briefs) == 1 else None
    payload = None
    for index, path in sites:
        try:
            items[index], payload = survey(path, primary)
        except Exception:
            items[index] = receipt('blocked', '请核对场地格式、米制单位、闭合边界和接驳点')
    if any(item['state'] == 'blocked' for item in items):
        check = receipt('blocked', '有附件未通过读取，请修正后重试')
    elif len(briefs) > 1 or len(sites) > 1:
        check = receipt('pending', '请保留一份主任务书和至多一份场地几何，其余改为参考')
    elif not primary:
        check = receipt('pending', '请上传任务书或输入委托正文')
    else:
        check = offline(payload or intake(primary))
    return dict(items=items, check=check)


if __name__ == '__main__':
    request = decode(sys.stdin.buffer.read())
    with TemporaryDirectory() as folder:
        result = inspect(request['files'], request['text'], Path(folder).resolve())
    sys.stdout.buffer.write(encode(result))
