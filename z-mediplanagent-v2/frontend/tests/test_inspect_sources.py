"""Run the same local-only inspection command as the Vite server."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase, main

from pypdf import PdfWriter

ROOT = Path(__file__).resolve().parents[2]
SITE = (ROOT / 'examples/site_engineering_only.json').read_bytes()
BRIEF = '设置诊室1间。'.encode()


class InspectSources(TestCase):
    def inspect(self, *attachments, text=''):
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for index, (role, suffix, data) in enumerate(attachments):
                path = Path(directory).resolve() / f'{index}.{suffix}'
                path.write_bytes(data)
                files.append(dict(role=role, path=str(path)))
            output = subprocess.run(
                [sys.executable, '-I', '-B', '-X', 'utf8', 'frontend/dev/inspect_sources.py'],
                cwd=ROOT, input=json.dumps(dict(files=files, text=text)), capture_output=True,
                text=True, encoding='utf-8', timeout=30,
            )
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertNotIn(directory, output.stdout)
            result = json.loads(output.stdout)
            self.assertEqual(len(result['items']), len(files))
            return result['items'], result['check']

    def test_notes_stay_outside_the_brief_and_site(self):
        items, checked = self.inspect(('site', 'json', SITE), ('brief', 'txt', BRIEF), text='备注')
        self.assertEqual([i['state'] for i in items], ['read', 'read'])
        self.assertIn('㎡', items[0]['detail'])
        self.assertIn('诊室', items[1]['preview'])
        self.assertEqual(checked['state'], 'checked')
        self.assertEqual(set(checked['roles']), {'Lead', 'Analyst', 'Topology', 'Layout'})
        _, typed = self.inspect(('site', 'json', SITE), text=BRIEF.decode())
        self.assertEqual(typed['project'], checked['project'])

    def test_two_briefs_or_sites_require_a_choice(self):
        for extra in [('brief', 'md', BRIEF), ('site', 'json', SITE)]:
            _, check = self.inspect(('brief', 'txt', BRIEF), ('site', 'json', SITE), extra)
            self.assertEqual(check['state'], 'pending')
            self.assertNotIn('project', check)

    def test_no_silent_replacement_by_typed_text(self):
        for kind, suffix in [('brief', 'pdf'), ('brief', 'docx'), ('brief', 'doc'), ('site', 'dxf')]:
            items, check = self.inspect((kind, suffix, b'invalid'), text=BRIEF.decode())
            self.assertEqual(items[0]['state'], 'blocked')
            self.assertEqual(check['state'], 'blocked')

    def test_only_references_and_no_geometry(self):
        items, report = self.inspect(('reference', 'png', b'image'))
        self.assertEqual(items[0]['state'], 'reference')
        self.assertEqual(report['state'], 'pending')
        _, check = self.inspect(text=BRIEF.decode())
        self.assertEqual(check['state'], 'pending')
        self.assertIn('project', check)
        self.assertIn('DXF', check['detail'])

    def test_blank_pdf_cannot_become_a_brief_or_override_geometry(self):
        from io import BytesIO
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        buffer = BytesIO()
        pdf.write(buffer)
        data = buffer.getvalue()
        items, check = self.inspect(('site', 'pdf', data), ('site', 'json', SITE), ('brief', 'txt', BRIEF))
        self.assertEqual(items[0]['state'], 'reference')
        self.assertEqual(check['state'], 'checked')
        items, check = self.inspect(('brief', 'pdf', data))
        self.assertEqual(items[0]['state'], 'blocked')
        self.assertEqual(check['state'], 'blocked')


if __name__ == '__main__':
    main()
