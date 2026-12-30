"""Local, synthetic Office and CAD source files. No project material is required."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile, ZIP_DEFLATED

from app.commission import intake
from app.launch import launch
from core.data import Denied


def word(body):
    return ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{body}</w:body></w:document>').encode()


def paragraph(text):
    return f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>'


def polyline(layer, points, *, closed=1):
    header = [(0, 'LWPOLYLINE'), (8, layer), (90, len(points)), (70, closed)]
    return header + [pair for x, y in points for pair in ((10, x), (20, y))]


def drawing(*entities, units=6):
    pairs = [(0, 'SECTION'), (2, 'HEADER'), (9, '$INSUNITS'), (70, units), (0, 'ENDSEC'),
             (0, 'SECTION'), (2, 'ENTITIES')]
    for entity in entities:
        pairs.extend(entity)
    pairs.extend([(0, 'ENDSEC'), (0, 'EOF')])
    return ''.join(f'{code:3d}\r\n{value}\r\n' for code, value in pairs).encode()


class SourceIntake(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.docx = Path(folder.name) / 'source.docx'
        self.cad = Path(folder.name) / 'survey.dxf'
        self.brief = Path(folder.name) / 'brief.txt'
        self.brief.write_text('设置候诊厅。', encoding='utf-8')
        self.boundary = polyline('SITE', [(0, 0), (90, 0), (90, 80), (0, 80)])
        self.limit = polyline('OP-LIMIT', [(20, 25), (72, 25), (72, 41), (61, 41), (61, 56), (20, 56)])
        self.marker = polyline('ENTRANCE', [(30, 22), (34, 22), (32, 24.5)])

    def write_docx(self, xml):
        with ZipFile(self.docx, 'w', compression=ZIP_DEFLATED) as archive:
            archive.writestr('[Content_Types].xml',
                             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                             '<Override PartName="/word/document.xml" ContentType="application/'
                             'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
            archive.writestr('word/document.xml', xml)

    def test_word_table_survives_in_order_and_cad_keeps_only_nearby_suggestions(self):
        table = ('<w:tbl><w:tr><w:tc>' + paragraph('科别') + '</w:tc><w:tc>' +
                 paragraph('全科') + paragraph('儿科') + '</w:tc></w:tr></w:tbl>')
        self.write_docx(word(paragraph('委托') + table + paragraph('采血') + '<w:p/>'))
        outer = polyline('ENTRANCE', [(32, 1.5), (31, 0), (33, 0)])
        leaving = polyline('ENTRANCE', [(75.5, 32), (73, 33), (73, 31)])
        self.cad.write_bytes(drawing(self.boundary, self.limit, outer, self.marker, leaving))
        data = intake(self.docx, self.cad)
        project = data['project']
        expected = '委托\n科别\t全科\n儿科\n采血\n'
        self.assertEqual(project['commission'], expected)
        self.assertEqual(project['source_sha256'], sha256(expected.encode()).hexdigest())
        site = project['layout_site']
        self.assertEqual(site['redline'], [[0, 0], [90, 0], [90, 80], [0, 80], [0, 0]])
        self.assertEqual(site['buildable'], [[20, 25], [72, 25], [72, 41], [61, 41],
                                             [61, 56], [20, 56], [20, 25]])
        self.assertEqual(site['entrances'], [
            dict(id='ref_1', role='suggested', point=[32, 24.5]),
            dict(id='ref_2', role='suggested', point=[75.5, 32]),
        ])
        result = launch('check', data)
        self.assertEqual((result['site_status'], result['attempts']), ('supplied', 0))

    def test_text_runs_hyperlink_label_and_breaks_preserve_order_without_fetching(self):
        self.docx = self.docx.with_name("项目委托.DOCX")
        self.write_docx(word('<w:p><w:r><w:t>说明</w:t><w:tab/><w:t>正文</w:t><w:br/></w:r>'
                             '<w:hyperlink><w:r><w:t>引文</w:t></w:r></w:hyperlink></w:p>'))
        self.assertEqual(intake(self.docx)["project"]["commission"], "说明\t正文\n引文")

    def test_rejects_mislabelled_text_unsafe_xml_and_unresolved_revisions(self):
        self.docx.write_bytes(b'%PDF-1.7')
        with self.assertRaisesRegex(Denied, "invalid_source"):
            intake(self.docx)
        self.cad.write_bytes(b'not a survey\n')
        with self.assertRaisesRegex(Denied, "invalid_dxf"):
            intake(self.brief, self.cad)
        for raw in (b'<bad', b'<!DOCTYPE html>' + word(paragraph('正文')),
                    b'<!DOCTYPE doc [<!ENTITY x "secret">]>' + word(paragraph('&x;'))):
            self.write_docx(raw)
            with self.assertRaisesRegex(Denied, "invalid_source"):
                intake(self.docx)
        self.write_docx(word('<w:ins>' + paragraph('尚未接受') + '</w:ins>'))
        with self.assertRaisesRegex(Denied, "unsupported_word_structure"):
            intake(self.docx)

    def test_zip_is_bounded_before_and_after_decompression(self):
        self.write_docx(word(paragraph('x' * 4_000_000)))
        self.assertLess(self.docx.stat().st_size, 10_000)
        with self.assertRaisesRegex(Denied, "invalid_source"):
            intake(self.docx)
        self.write_docx(word(paragraph('x' * 200_001)))
        with self.assertRaisesRegex(Denied, "invalid_source"):
            intake(self.docx)
        with self.docx.open('wb') as stream:
            stream.truncate(32_000_001)
        with self.assertRaisesRegex(Denied, "invalid_source"):
            intake(self.docx)

    def test_rejects_symlink_before_parsing_a_valid_file(self):
        self.write_docx(word(paragraph('正文')))
        alias = self.docx.with_name('linked.docx')
        try:
            alias.symlink_to(self.docx)
        except OSError as error:
            self.skipTest(str(error))
        with self.assertRaisesRegex(Denied, "invalid_source"):
            intake(alias)

    def test_surveys_must_be_in_metres_with_unique_closed_boundaries(self):
        for raw, reason in [
            (drawing(self.boundary, self.limit, self.marker, units=4), 'dxf_metres_required'),
            (drawing(self.boundary, self.limit, self.limit, self.marker), 'ambiguous_dxf_boundary'),
            (drawing(self.boundary, self.marker), 'ambiguous_dxf_boundary'),
            (drawing(self.boundary, self.limit + [(42, '0.45')], self.marker), 'unsupported_dxf_geometry'),
            (drawing(self.boundary, self.limit, self.marker)[:-10], 'invalid_dxf'),
            (drawing(self.boundary, polyline('OP-LIMIT', [(5, 9), (7, 8), (6, 6)], closed=0),
                     self.marker), 'closed_polyline_required'),
        ]:
            with self.subTest(reason=reason):
                self.cad.write_bytes(raw)
                with self.assertRaisesRegex(Denied, reason):
                    intake(self.brief, self.cad)

    def test_rejects_ambiguous_or_missing_entrance_markers(self):
        distant = polyline("ENTRANCE", [(40, 1), (42, 1), (41, 3)])
        scalene = polyline("ENTRANCE", [(29, 22), (34, 22), (32, 24)])
        for arrows, reason in [([scalene], "ambiguous_dxf_entrance"),
                               ([self.marker, self.marker], "ambiguous_dxf_entrance"),
                               ([distant], "dxf_entrances_required")]:
            self.cad.write_bytes(drawing(self.boundary, self.limit, *arrows))
            with self.assertRaisesRegex(Denied, reason):
                intake(self.brief, self.cad)
        self.cad.write_bytes(drawing(self.boundary, polyline("OP-LIMIT", [(20, 0), (40, 0),
                                                                          (40, 20), (20, 20)]),
                                     polyline("ENTRANCE", [(31, 1), (33, 1), (32, 3)])))
        with self.assertRaisesRegex(Denied, "ambiguous_dxf_entrance"):
            intake(self.brief, self.cad)
