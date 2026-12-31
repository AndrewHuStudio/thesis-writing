"""Small native PDFs test the public intake without distributing a commission."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.commission import intake
from infrastructure.data import Denied


def document(*pages):
    objects = ['<< /Type /Catalog /Pages 2 0 R >>',
               f"<< /Type /Pages /Kids [{' '.join(f'{4+2*i} 0 R' for i in range(len(pages)))}] /Count {len(pages)} >>",
               '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    for page in pages:
        objects.extend([
            '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F 3 0 R >> >> '
            f'/MediaBox [0 0 400 400] /Contents {len(objects)+2} 0 R >>',
            f'<< /Length {len(page)} >>\nstream\n{page}\nendstream'])
    raw = b'%PDF-1.4\n'
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(raw))
        raw += f'{index} 0 obj\n{obj}\nendobj\n'.encode()
    offset = len(raw)
    raw += f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode()
    raw += ''.join(f'{pos:010} 00000 n \n' for pos in offsets).encode()
    return raw + f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{offset}\n%%EOF\n'.encode()


def line(x, y, text):
    return f'BT /F 10 Tf {x} {y} Td ({text}) Tj ET\n'


class PdfCommission(unittest.TestCase):
    def read(self, raw):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / 'brief.pdf'
            path.write_bytes(raw)
            return intake(path)['project']

    def test_body_table_continuation_and_page_order_survive_intake(self):
        page = (line(12, 380, 'Brief') + '10 240 300 100 re S 10 290 m 310 290 l S 160 240 m 160 340 l S\n'
                + line(15, 316, 'Room') + line(170, 316, 'Number') + line(15, 271, 'Consultation')
                + line(15, 254, 'room') + line(170, 271, '12') + line(12, 200, 'Staff access'))
        project = self.read(document(page, line(12, 360, 'Separate exit')))
        text = project['commission']
        self.assertIn('Room\tNumber\nConsultation room\t12', text)
        self.assertEqual(text.count('Consultation'), 1)
        self.assertLess(text.index('Brief'), text.index('Room'))
        self.assertLess(text.index('Staff access'), text.index('Separate exit'))
        self.assertEqual(project['source_sha256'], sha256(text.encode()).hexdigest())
        self.assertNotIn('layout_site', project)

    def test_paginated_breaks_do_not_turn_one_obligation_into_unrelated_fragments(self):
        header = line(16, 380, 'Hospital study')
        page = header + line(16, 310, 'Patient ' * 10 + 'access') + line(16, 296, 'requirements.')
        text = self.read(document(page, header + line(16, 301, 'Next section')))['commission']
        self.assertNotIn('Hospital study', text)
        self.assertIn('access requirements.', text)
        self.assertIn('Next section', text)

    def test_same_cell_can_name_two_distinct_service_scales(self):
        from services.documents.requirements import bind
        from services.documents.spatial_program import planning_context
        scale = """项目\t暂定规模\t设计说明
全院总建筑面积\t约 101,000 m²\t含地上和地下。
门诊部建筑面积\t约 13,000 m²\t已包含在总建筑面积内。
首层设计范围\t8,000 m²\t范围内统筹建筑和庭院。
首层建筑面积\t约 5,000 m²\t面积调整须说明原因。
日均就诊量\t门诊部约 2,000 人次
首层约 800 人次\t其中内科约 500 人次，儿科约 300 人次。急诊约 100 人次另计。
暂按最忙一小时接诊全天的 10% 估算，门诊部约 200 人次，其中首层约 80 人次。"""

        def rows(text):
            return [(r['scope'], r['value']) for r in planning_context(bind(dict(commission=text), 1))['demand']]
        expected = rows(scale)
        self.assertEqual(expected[:2], [('outpatient', 2000), ('single_storey', 800)])
        self.assertEqual(expected, rows(scale.replace('人次\n首层', '人次首层')))

    def test_unreadable_page_does_not_silently_disappear(self):
        for raw in [document(''), document(line(10, 30, 'Brief'), '10 10 40 20 re S')]:
            with self.assertRaisesRegex(Denied, 'pdf_text_required'):
                self.read(raw)

    def test_broken_file_rejected(self):
        for raw in (b'%PDF-1.7\n%%EOF', b'not a pdf'):
            with self.assertRaisesRegex(Denied, 'invalid_source'):
                self.read(raw)
