"""Exercise publishing with a local bare remote, including real Git hooks."""
import contextlib
import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import milestone
import test_receive


class MilestoneTests(unittest.TestCase):
    def setUp(self):
        fixture = test_receive.ReceiveTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        self.root = fixture.target.resolve()
        self.git = lambda *args: fixture.git(self.root, *args)
        self.remote = lambda *args: fixture.git(fixture.remote, *args)
        self.enterContext(patch.object(milestone, 'DEFAULT_REMOTE',
                                       self.git('remote', 'get-url', 'origin')))
        self.path = self.root / '阶段成果.md'
        self.path.write_text('完成', encoding='utf-8')
        self.args = SimpleNamespace(branch='main', base=self.git('rev-parse', 'HEAD'),
                                    message='阶段成果验收通过', files=[self.path.name],
                                    approved_tree=None, verified_public=False)

    def run_sync(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            milestone.publish(self.root, self.args)
        return output.getvalue()

    def preview(self):
        self.args.approved_tree = self.run_sync().split('tree=')[-1].strip()
        self.assertFalse(self.git('diff', '--cached', '--name-only'))
        self.assertEqual(self.remote('rev-parse', 'main'), self.args.base)
        self.args.verified_public = True

    def test_only_selected_files(self):
        (self.root / 'paper.md').write_text('draft')
        self.preview()
        self.assertIn('远端已核实', self.run_sync())
        self.assertEqual(self.remote('show', 'main:paper.md'), 'initial')
        self.assertEqual(self.remote('show', 'main:阶段成果.md'), '完成')
        self.assertEqual(self.git('diff', '--name-only'), 'paper.md')

    def test_new_branch(self):
        self.args.branch = 'experiment/new'
        self.git('switch', '-c', self.args.branch)
        self.preview()
        self.run_sync()
        self.assertEqual(self.remote('rev-parse', 'main'), self.args.base)
        self.assertEqual(self.remote('rev-parse', self.args.branch), self.git('rev-parse', 'HEAD'))

    def test_review_required_and_stale_preview(self):
        self.preview()
        self.args.verified_public = False
        with self.assertRaises(RuntimeError):
            self.run_sync()
        self.args.verified_public = True
        self.path.write_text('modified')
        with self.assertRaises(RuntimeError):
            self.run_sync()
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.args.base)

    def test_remote_advanced(self):
        self.preview()
        self.fixture.publish()
        with self.assertRaisesRegex(RuntimeError, '起点不同'):
            self.run_sync()
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.args.base)

    def test_existing_index(self):
        self.git('add', self.path.name)
        before = self.git('write-tree')
        with self.assertRaisesRegex(RuntimeError, '暂存'):
            self.run_sync()
        self.assertEqual(before, self.git('write-tree'))

    def test_sensitive_files(self):
        for name in ['.env', 's-门诊平面生成系统/x.py', 'logs/x', '../x', 'tmp/x', 'x.pem']:
            with self.assertRaisesRegex(RuntimeError, '路径'):
                milestone.check_file(self.root, name)
        self.path.write_text('token = ' + 'x' * 22)
        with self.assertRaisesRegex(RuntimeError, '敏感'):
            self.run_sync()

    def test_refused_push(self):
        self.preview()
        hook = self.fixture.remote / 'hooks' / 'pre-receive'
        hook.write_text('#!/bin/sh\nexit 1\n', newline='\n')
        hook.chmod(0o755)
        with self.assertRaises(RuntimeError):
            self.run_sync()
        self.assertNotEqual(self.git('rev-parse', 'HEAD'), self.args.base)
        self.assertEqual(self.remote('rev-parse', 'main'), self.args.base)
