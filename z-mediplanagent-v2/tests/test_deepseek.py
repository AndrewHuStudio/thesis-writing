"""Transport boundary. No test here sends a real request or loads the operator's key."""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from infrastructure.data import Denied
from infrastructure.deepseek import DeepSeek, MODEL, ENDPOINT


class DeepSeekTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        folder = Path(directory.name).resolve()
        self.db = folder / 'run.db'
        self.settings = folder / '.env'
        self.settings.write_text(f'BaseURL=https://tokease.cn/v1/\nAGENT_MODEL={MODEL}\nAPI_KEY=sample\n')
        self.enterContext(patch('infrastructure.deepseek.SETTINGS', self.settings))
        self.transport = self.enterContext(patch.object(httpx.Client, 'send'))
        self.job = dict(thread_id='example', turn=0, role='Analyst',
                        messages=[{'role': 'user', 'content': 'Check this area'}],
                        tools=[{'type': 'function', 'function': {'name': 'area'}}])

    def test_cached_tool_call_after_restart(self):
        response = {'choices': [{'finish_reason': 'tool_calls', 'message': {
            'role': 'assistant', 'content': None, 'tool_calls': [{
                'id': 't', 'type': 'function',
                'function': {'name': 'area', 'arguments': '{"length":3}'}}]}}],
                    'usage': {'prompt_tokens': 8, 'completion_tokens': 2, 'total_tokens': 10}}
        self.transport.return_value = httpx.Response(200, json=response)
        result = DeepSeek(self.db).invoke(**self.job)
        self.assertEqual(result.tool_calls[0]['args'], {'length': 3})
        self.assertEqual(result.usage_metadata['total_tokens'], 10)
        self.assertEqual(result, DeepSeek(self.db).invoke(**self.job))
        self.assertEqual(DeepSeek(self.db).usage('example')['total_tokens'], 10)
        self.assertEqual(DeepSeek(self.db).usage('other')['requests'], 0)
        with self.assertRaisesRegex(Denied, 'turn_conflict'):
            DeepSeek(self.db).invoke(**(self.job | {'role': 'Lead'}))
        self.transport.assert_called_once()
        request = self.transport.call_args.kwargs['request']
        self.assertEqual(str(request.url), ENDPOINT)
        self.assertIn(b'"parallel_tool_calls":false', request.content)
        with sqlite3.connect(self.db) as connection:
            records = '\n'.join(connection.iterdump())
        self.assertNotIn('Check this area', records)
        self.assertNotIn('sample', records)

    def test_timeout_survives_restart_and_blocks_next_send(self):
        self.transport.side_effect = httpx.ReadTimeout('never expose the request')
        for turn in (0, 0, 1):
            with self.assertRaisesRegex(Denied, '^delivery_unknown$'):
                DeepSeek(self.db).invoke(**(self.job | {'turn': turn}))
        self.transport.assert_called_once()
        self.assertEqual(DeepSeek(self.db).usage('example')['unknown'], 1)

    def test_wrong_host_or_duplicate_setting_never_sends(self):
        text = self.settings.read_text()
        for invalid in (text.replace('tokease.cn', 'tokease.cn.example'), text + 'API_KEY=two'):
            self.settings.write_text(invalid)
            with self.assertRaises(Denied):
                DeepSeek(self.db).invoke(**self.job)
        self.transport.assert_not_called()

    def test_rejection_never_redirects_or_retries(self):
        self.transport.return_value = httpx.Response(307, headers={'Location': 'https://example.com'})
        for _ in range(2):
            with self.assertRaisesRegex(Denied, '^provider_http_307$'):
                DeepSeek(self.db).invoke(**self.job)
        self.transport.assert_called_once()
        self.assertEqual(DeepSeek(self.db).usage('example')['failed'], 1)
