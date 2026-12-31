"""Transport boundary. No test here sends a real request or loads the operator's key."""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from infrastructure.data import Denied, decode, encode, fingerprint
from infrastructure.deepseek import DeepSeek, MODEL, ENDPOINT, request_body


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

    def test_replay_and_transport_keep_original_bytes_with_or_without_tools(self):
        messages = [{'role': 'user', 'content': '核算面积'}]
        base = dict(model=MODEL, messages=messages, stream=False)
        self.transport.return_value = httpx.Response(307)
        for turn, tools in enumerate(([], self.job['tools'])):
            expected = encode(base if not tools else dict(base, tools=tools, parallel_tool_calls=False))
            with self.assertRaisesRegex(Denied, '^provider_http_307$'):
                DeepSeek(self.db).invoke(**(self.job | dict(turn=turn, messages=messages, tools=tools)))
            self.assertEqual(self.transport.call_args.kwargs['request'].content, expected)
            self.assertEqual(encode(request_body(messages, tools)), expected)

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

    def test_long_response_keeps_connect_write_and_pool_limits(self):
        reply = {'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'ok'}}]}
        self.transport.return_value = httpx.Response(200, json=reply)
        with patch('infrastructure.deepseek.monotonic', side_effect=[0, 1, 420, 420]):
            self.assertEqual(DeepSeek(self.db).invoke(**self.job).content, 'ok')
        request = self.transport.call_args.kwargs['request']
        self.assertEqual(request.extensions['timeout'], dict(read=420, connect=15, write=30, pool=180))

    def test_truncated_tool_is_never_decoded_executed_or_resent(self):
        reply = dict(choices=[dict(finish_reason='length', message=dict(
            role='assistant', content='private', reasoning_content='private',
            tool_calls=[dict(function=dict(name='solve', arguments='{"partial":'))]))],
            usage=dict(prompt_tokens=4, completion_tokens=10, total_tokens=14))
        self.transport.return_value = httpx.Response(200, json=reply)
        for _ in range(2):
            with self.assertRaisesRegex(Denied, '^incomplete_response$'):
                DeepSeek(self.db).invoke(**self.job)
        self.transport.assert_called_once()
        with sqlite3.connect(self.db) as db:
            answer, = db.execute('SELECT answer FROM ds1_requests').fetchone()
        self.assertEqual(decode(answer), dict(finish_reason='length', usage_metadata=dict(
            input_tokens=4, output_tokens=10, total_tokens=14)))
        counts = DeepSeek(self.db).usage('example')
        self.assertEqual((counts['failed'], counts['total_tokens'], counts['unreported']), (1, 14, 0))

    def test_untrusted_finish_reason_and_usage_are_not_archived(self):
        reply = dict(choices=[dict(finish_reason='private', message=dict(role='assistant'))],
                     usage=dict(prompt_tokens='private', completion_tokens=1, total_tokens=2))
        self.transport.return_value = httpx.Response(200, json=reply)
        with self.assertRaisesRegex(Denied, '^incomplete_response$'):
            DeepSeek(self.db).invoke(**self.job)
        with sqlite3.connect(self.db) as db:
            answer, = db.execute('SELECT answer FROM ds1_requests').fetchone()
        self.assertEqual(decode(answer), dict(finish_reason='other', usage_metadata=None))

    def test_timeout_survives_restart_and_blocks_next_send(self):
        self.transport.side_effect = httpx.ReadTimeout('never expose the request')
        for turn in (0, 0, 1):
            with self.assertRaisesRegex(Denied, '^delivery_unknown$'):
                DeepSeek(self.db).invoke(**(self.job | {'turn': turn}))
        self.transport.assert_called_once()
        self.assertEqual(DeepSeek(self.db).usage('example')['unknown'], 1)

    def test_legacy_cache_does_not_create_or_backfill_manifests(self):
        body = dict(model=MODEL, messages=self.job['messages'], stream=False, tools=self.job['tools'],
                    parallel_tool_calls=False)
        digest = fingerprint([self.job['role'], body])
        with sqlite3.connect(self.db) as db:
            db.execute('''CREATE TABLE ds1_requests (
                thread_id TEXT, turn INTEGER, role TEXT, digest TEXT, status TEXT, answer BLOB,
                elapsed_ms INTEGER DEFAULT 0, started_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (thread_id, turn))''')
            db.execute('''INSERT INTO ds1_requests(thread_id,turn,role,digest,status,answer)
                       VALUES ('example',0,'Analyst',?,'ok',?)''', (digest, encode({'content': 'saved'})))
        self.assertEqual(DeepSeek(self.db).invoke(**self.job).content, 'saved')
        self.transport.assert_not_called()
        with sqlite3.connect(self.db) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='request_parts'").fetchone())
        self.transport.return_value = httpx.Response(307)
        with self.assertRaisesRegex(Denied, '^provider_http_307$'):
            DeepSeek(self.db).invoke(**(self.job | dict(turn=1)))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT turn FROM request_parts").fetchall(), [(1,)])

    def test_manifest_records_only_allowed_names_and_hashes_before_transport(self):
        messages = [
            {'role': 'system', 'content': 'private instruction'},
            {'role': 'user', 'content': '{"工作记忆":[],"委托":"private brief","private field":1}'},
            {'role': 'tool', 'content': 'private research'},
        ]
        tools = [{'type': 'function', 'function': {'name': name}} for name in ('solve', 'private tool')]
        body = dict(model=MODEL, messages=messages, stream=False, tools=tools, parallel_tool_calls=False)

        def inspect(request, **kwargs):
            self.assertEqual(request.content, encode(body))
            with sqlite3.connect(self.db) as db:
                row = db.execute('''SELECT digest, status, manifest FROM ds1_requests
                                  JOIN request_parts USING(thread_id, turn)
                                  WHERE thread_id='example' AND turn=0''').fetchone()
            self.assertEqual(row[:2], (fingerprint(['Analyst', body]), 'delivery_unknown'))
            self.assertEqual(decode(row[2]), dict(
                schema=1, model=MODEL, fields=['委托', '工作记忆'], tools=['solve'],
                bytes=len(request.content), receipts=1,
                hashes=dict(system=fingerprint(messages[:1]), context=fingerprint(messages[1:2]),
                            history=fingerprint(messages[2:]), tools=fingerprint(tools))))
            raise httpx.ReadTimeout('no response')

        self.transport.side_effect = inspect
        with self.assertRaisesRegex(Denied, '^delivery_unknown$'):
            DeepSeek(self.db).invoke(**(self.job | dict(messages=messages, tools=tools)))
        self.transport.assert_called_once()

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
