"""Native HTTP framing against memory only. No socket, credentials or agent reply."""
from contextlib import closing
from http.client import BadStatusLine, HTTPConnection, IncompleteRead, RemoteDisconnected
from io import BufferedReader, BytesIO
from pathlib import Path
from socket import SocketIO, gaierror
from ssl import SSLCertVerificationError, SSLError
from tempfile import TemporaryDirectory
from threading import Event
from time import time
import unittest

from app.launch import assemble
from core import provider, runtime
from core.attempts import fixed_reason
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import policies
from core.host import MODEL
from core.store import Journal


class Offline:
    """Use stdlib connect/request/getresponse, substituting only its disconnected byte stream."""
    def __init__(self, packet=b"", *, connect=None, write=None, wait=None):
        self.packet = packet
        self.connect_error, self.write_error, self.wait_error = connect, write, wait
        self.opens = self.connections = self.posts = self.reads = 0
        self.timeout = None
        self.wait_timeout = None
        self.limits = []
        self.cutoff = Event()

    def open(self, timeout):
        self.opens += 1
        connection = HTTPConnection("offline.invalid", timeout=timeout)
        connection._create_connection = self.connect
        return connection

    def connect(self, addr, timeout, source_address):
        self.connections += 1
        self.settimeout(timeout)
        if self.connect_error:
            raise self.connect_error
        return self

    def settimeout(self, seconds):
        self.limits.append(seconds)
        self.timeout = seconds

    def setsockopt(self, *args):
        pass

    def sendall(self, data):
        if data.startswith(b"POST "):
            self.posts += 1
        if self.write_error:
            raise self.write_error

    def makefile(self, mode):
        self.wait_timeout = self.timeout
        if self.wait_error:
            raise self.wait_error
        self.parts = iter(self.packet if isinstance(self.packet, tuple) else (self.packet,))
        self.stream = SocketIO(self, mode)
        return BufferedReader(self.stream)

    def recv_into(self, buffer):
        self.reads += 1
        part = next(self.parts, b"")
        if callable(part):
            part = part()
        if isinstance(part, Exception):
            raise part
        buffer[:len(part)] = part
        return len(part)

    def _decref_socketios(self):
        pass

    def close(self):
        pass

    def shutdown(self, mode):
        self.cutoff.set()


class Transport(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.project = decode((root / "examples/commission_five_specialties.json").read_bytes())["project"]
        self.roles, tools, self.prompts = assemble()
        self.permissions = Permissions(tools, False)
        tmp = TemporaryDirectory(dir=root / "tests")
        self.addCleanup(tmp.cleanup)
        self.journal = Journal(Path(tmp.name) / "transport.sqlite")
        self.session = self.journal.begin("unit", "offline", "run", 0, {"project": self.project}, 32)
        self.addCleanup(self.session.close)
        self.wires = policies(self.roles, self.prompts, self.permissions, self.project,
                              reads=self.session.reads)

    def test_distinct_native_failures_are_bounded_codes(self):
        for error, code in (
            (gaierror("private"), "dns_error"), (SSLCertVerificationError("private"), "tls_certificate"),
            (SSLError("private"), "tls_error"), (TimeoutError("private"), "timeout"),
            (ConnectionRefusedError("private"), "connection_refused"),
            (ConnectionResetError("private"), "connection_reset"), (BrokenPipeError("private"), "broken_pipe"),
            (RemoteDisconnected("private"), "remote_disconnect"), (IncompleteRead(b"private"), "short_read"),
            (BadStatusLine("private"), "http_protocol"), (ValueError("private"), "transport_error"),
        ):
            with self.subTest(category=code):
                self.assertEqual(fixed_reason(error, "transport_error"), code)

    def test_single_socket_limit_reaches_header_read_unchanged(self):
        wire = Offline(wait=TimeoutError())
        with closing(wire.open(60)) as connection:
            connection.request("POST", "/", b"")
            with self.assertRaises(TimeoutError):
                connection.getresponse()
        self.assertEqual((wire.connections, wire.posts, wire.wait_timeout), (1, 1, 60))

    def failure(self, wire, *, expires=None, guard=None):
        def complete(role, attempt, messages, tools):
            raw = provider.body(MODEL, messages, tools, policy=self.wires[role])
            seq = provider.reserve_request(self.session, role, attempt, raw)
            return provider._exchange(self.session, seq, guard or self.session.status,
                                      expires if expires is not None else time() + 300, wire.open,
                                      lambda conn: conn.request("POST", "/", raw))
        with self.assertRaises(Denied) as error:
            runtime.collaborate(self.roles, self.prompts, self.project["commission"], self.session,
                                self.permissions, self.session.status, complete)
        report = self.journal.read_terminal("unit")
        self.assertEqual((report["terminal"], report["attempts"]), ("blocked", 1))
        self.assertEqual(len(report["steps"]), 1)
        self.assertLessEqual(max(wire.connections, wire.posts, wire.opens), 1)
        self.assertNotIn(b"private", encode(report))
        self.assertNotIn(b"offline.invalid", encode(report))
        with self.journal.transaction() as db:
            summary, = db.execute("SELECT summary FROM attempt_steps").fetchone()
        self.assertFalse(b"private" in summary or b"offline.invalid" in summary)
        self.assertFalse(self.project["commission"].encode() in summary)
        self.assertNotIn(self.project["commission"], encode(report).decode())
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.reserve("Analyst", "later", "unused")
        return str(error.exception), report["steps"][0]

    def check_failure(self, wire, phase, reason, delivery, status=None, **options):
        code, step = self.failure(wire, **options)
        self.assertEqual(code, reason)
        self.assertEqual((step["phase"], step["reason"], step["outcome"]), (phase, reason, "failed"))
        self.assertEqual((step["delivery"], step.get("http_status")), (delivery, status))
        self.assertIsNone(step["usage"])
        self.assertIs(type(step["elapsed_ms"]), int)
        self.assertGreaterEqual(step["elapsed_ms"], 0)
        self.assertEqual(wire.posts, int(delivery != "not_sent"))
        return step

    def test_before_request_expired_never_opens(self):
        wire = Offline()
        step = self.check_failure(wire, "pre_request", "expired", "not_sent", expires=time() - 1)
        self.assertEqual(wire.opens, 0)
        self.assertEqual(step["timing"], dict(response_read="not_started", timeout_source="authorization",
                                              timeout_trigger="deadline"))

    def test_failed_connect_does_not_attempt_http(self):
        self.check_failure(Offline(connect=gaierror("private")), "connect", "dns_error", "not_sent")

    def test_guard_after_connect_still_blocks_before_write(self):
        wire = Offline()

        def guard():
            if wire.connections:
                wire.cutoff.wait(timeout=0.015)
                raise Denied("stopped")

        self.check_failure(wire, "pre_request", "stopped", "not_sent", guard=guard)
        self.assertEqual(wire.connections, 1)
        self.assertGreaterEqual(self.journal.read_terminal("unit")["steps"][0]["elapsed_ms"], 10)

    def test_local_write_ahead_failure_never_starts_post(self):
        with self.journal.transaction() as db:
            db.execute("""CREATE TRIGGER reject_write BEFORE UPDATE ON attempt_steps
                WHEN json_extract(CAST(NEW.summary AS TEXT),'$.delivery')='unknown'
                BEGIN SELECT RAISE(ABORT, 'private'); END""")
        step = self.check_failure(Offline(), "record_request", "record_error", "not_sent")
        self.assertIn("connected_ms", step["timing"])
        self.assertNotIn("written_ms", step["timing"])
        self.assertEqual(step["timing"]["response_read"], "not_started")

    def test_failed_write_is_uncertain(self):
        self.check_failure(Offline(write=BrokenPipeError("private")), "write", "broken_pipe", "unknown")

    def test_wait_timeout_never_proves_acceptance(self):
        wire = Offline(wait=TimeoutError("private"))
        step = self.check_failure(wire, "wait_response", "timeout", "unknown")
        self.assertEqual(step["timing"]["response_read"], "not_started")
        self.assertIn("written_ms", step["timing"])
        self.assertEqual(wire.limits[0], 60)
        self.assertGreater(wire.wait_timeout, 60)
        self.assertLessEqual(wire.wait_timeout, 120)

    def test_raw_read_without_a_byte(self):
        wire = Offline((TimeoutError("private"),))
        step = self.check_failure(wire, "wait_response", "timeout", "unknown")
        timing = step["timing"]
        self.assertEqual(timing["response_read"], "no_bytes")
        self.assertNotIn("first_byte_ms", timing)
        self.assertEqual((timing["timeout_source"], timing["timeout_trigger"]),
                         ("headers_window", "operation"))
        self.assertEqual(step["limits"]["wait_response"],
                         dict(source="headers_window", ms=int(wire.wait_timeout * 1000)))
        self.assertEqual(wire.reads, 1)

    def test_single_byte_before_status_line_timeout(self):
        wire = Offline((b"H", TimeoutError("private")))
        step = self.check_failure(wire, "wait_response", "timeout", "unknown")
        timing = step["timing"]
        self.assertEqual(timing["response_read"], "incomplete_headers")
        self.assertLessEqual(timing["written_ms"], timing["first_byte_ms"])
        self.assertNotIn("headers_ms", timing)
        self.assertEqual(wire.reads, 2)

    def test_header_fragment_timeout_even_after_status_line(self):
        wire = Offline((b"HTTP/1.1 200 OK\r\n", b"X-Private: private", TimeoutError()))
        step = self.check_failure(wire, "wait_response", "timeout", "unknown")
        self.assertEqual(step["timing"]["response_read"], "incomplete_headers")
        self.assertNotIn("headers_ms", step["timing"])
        self.assertEqual(wire.reads, 3)

    def test_disconnect_before_status_line_has_no_observed_bytes(self):
        wire = Offline()
        step = self.check_failure(wire, "wait_response", "remote_disconnect", "unknown")
        self.assertEqual(step["timing"]["response_read"], "no_bytes")
        self.assertNotIn("first_byte_ms", step["timing"])
        self.assertNotIn("timeout_source", step["timing"])
        self.assertEqual(wire.reads, 1)

    def test_interim_headers_are_not_the_final_headers(self):
        wire = Offline((b"HTTP/1.1 100 Continue\r\n\r\n", TimeoutError()))
        step = self.check_failure(wire, "wait_response", "timeout", "unknown")
        self.assertEqual(step["timing"]["response_read"], "incomplete_headers")
        self.assertNotIn("headers_ms", step["timing"])

    def test_eof_accepted_by_native_parser_does_not_prove_header_terminator(self):
        wire = Offline((b"HTTP/1.1 200 OK\r\n", b"Content-Type: application/json\r\nX-Test: private"))
        step = self.check_failure(wire, "parse_response", "invalid_json", "responded", 200)
        self.assertEqual(step["timing"]["response_read"], "incomplete_headers")
        self.assertNotIn("headers_ms", step["timing"])
        self.assertNotIn("body_ms", step["timing"])

    def test_unknown_stream_keeps_native_response_without_fabricated_byte_time(self):
        class Opaque(Offline):
            def makefile(self, mode):
                return BytesIO(self.packet)

        wire = Opaque(b"HTTP/1.1 503 Unavailable\r\n\r\n")
        step = self.check_failure(wire, "response_headers", "provider_rejected", "responded", 503)
        self.assertEqual(step["timing"]["response_read"], "unknown")
        self.assertNotIn("first_byte_ms", step["timing"])

    def test_fragmented_slow_response_preserves_buffered_body_and_order(self):
        def delayed(data):
            def fragment():
                Event().wait(0.045)
                return data
            return fragment

        wire = Offline((b"H", delayed(b"TTP/1.1 200 OK\r\nContent-Type: application/json\r\n"),
                        b"Content-Length: 2\r\n\r\n{", delayed(b"}")))
        step = self.check_failure(wire, "complete", "invalid_model_response", "responded", 200)
        timing = step["timing"]
        self.assertEqual(timing["response_read"], "complete_headers")
        points = [timing[k] for k in ("connected_ms", "written_ms", "first_byte_ms", "headers_ms", "body_ms")]
        self.assertEqual(points, sorted(points))
        self.assertLessEqual(points[-1], step["elapsed_ms"])
        self.assertGreaterEqual(points[3] - points[2], 30)
        self.assertGreaterEqual(points[4] - points[3], 30)
        self.assertEqual(wire.reads, 4)
        self.assertTrue(wire.stream.closed)
        self.assertNotIn("timeout_source", timing)
        self.assertEqual(step["limits"]["read_response"], dict(source="socket", ms=60000))

    def test_expiry_interrupts_partial_headers_without_another_read(self):
        wire = Offline()

        def stalled():
            self.assertTrue(wire.cutoff.wait(3))
            return b""

        wire.packet = (b"H", stalled)
        step = self.check_failure(wire, "wait_response", "timeout", "unknown", expires=time() + 1)
        timing = step["timing"]
        self.assertEqual(timing["response_read"], "incomplete_headers")
        self.assertEqual((timing["timeout_trigger"], timing["timeout_source"]), ("timer", "authorization"))
        self.assertEqual(wire.reads, 2)
        self.assertTrue(all(item["source"] == "authorization" and 0 <= item["ms"] <= 1000
                            for item in step["limits"].values()))

    def test_expiry_caps_all_socket_limits(self):
        wire = Offline(wait=RemoteDisconnected("private"))
        self.check_failure(wire, "wait_response", "remote_disconnect", "unknown", expires=time() + 12)
        self.assertTrue(all(0 < n <= 12 for n in wire.limits))

    def test_overall_cutoff_interrupts_a_still_active_stream(self):
        wire = Offline()
        with self.assertRaises(TimeoutError):
            with provider._bounded_io(wire, 0.03):
                self.assertTrue(wire.cutoff.wait(timeout=2))

    def test_reject_redirect_before_read_or_second_request(self):
        wire = Offline(b"HTTP/1.1 307 Temporary Redirect\r\nLocation: https://private.invalid\r\n\r\n")
        self.check_failure(wire, "response_headers", "provider_rejected", "responded", 307)

    def test_declared_body_truncated_despite_valid_json_prefix(self):
        wire = Offline(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 7\r\n\r\n{}")
        step = self.check_failure(wire, "read_response", "short_read", "responded", 200)
        self.assertIn("headers_ms", step["timing"])
        self.assertNotIn("body_ms", step["timing"])

    def test_body_timeout_keeps_header_evidence_and_clipped_limit(self):
        wire = Offline((b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{",
                        TimeoutError("private")))
        step = self.check_failure(wire, "read_response", "timeout", "responded", 200, expires=time() + 12)
        timing = step["timing"]
        self.assertEqual((timing["response_read"], timing["timeout_source"]),
                         ("complete_headers", "authorization"))
        self.assertNotIn("body_ms", timing)
        self.assertEqual(step["limits"]["read_response"],
                         dict(source="authorization", ms=int(wire.timeout * 1000)))
        self.assertLessEqual(wire.timeout, wire.wait_timeout)

    def test_http_errors_are_separate_from_json_and_model_validation(self):
        wire = Offline(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\nprivate")
        self.check_failure(wire, "response_headers", "invalid_content_type", "responded", 200)

    def test_framed_empty_object_only_proves_transport_completion(self):
        wire = Offline(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}")
        self.check_failure(wire, "complete", "invalid_model_response", "responded", 200)
        self.assertEqual(wire.limits[-1], 60)

    def reserve(self):
        frame = runtime.prepare_turn(self.roles, self.prompts, self.session, self.permissions,
                                     "Lead", self.project["commission"], "1" * 32)
        raw = provider.body(MODEL, frame.messages, frame.definitions, policy=self.wires[frame.role])
        seq = provider.reserve_request(self.session, frame.role, fingerprint(1), raw)
        return seq, raw

    def test_native_chunked_completion_and_duplicate_debit_blocked_before_resend(self):
        wire = Offline((b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n",
                        b"\r\n1\r\n{\r\n1\r\n}\r\n0\r\n\r\n"))
        seq, raw = self.reserve()
        result = provider._exchange(self.session, seq, self.session.status, time() + 300, wire.open,
                                    lambda conn: conn.request("POST", "/", raw))
        self.assertEqual(result, (1, {}))
        with self.assertRaisesRegex(Denied, "no_progress"):
            provider.reserve_request(self.session, "Lead", fingerprint(2), raw)
        report = self.journal.read_terminal("unit")
        self.assertEqual((report["attempts"], report["stop"]["same_as"], report["stop"]["refused_sequence"]),
                         (1, 1, 2))
        step, = report["steps"]
        self.assertEqual((step["outcome"], step["delivery"], step["phase"]),
                         ("response", "responded", "complete"))
        self.assertLessEqual(step["timing"]["headers_ms"], step["timing"]["body_ms"])
        self.assertEqual((wire.opens, wire.connections, wire.posts, wire.reads), (1, 1, 1, 2))

    def test_untrusted_transport_metadata_never_enters_summary(self):
        seq, _ = self.reserve()
        for change in (dict(phase="private"), dict(elapsed_ms=True), dict(elapsed_ms=-3),
                       dict(http_status=200), dict(http_status=700), dict(http_status="private")):
            with self.subTest(change=change), self.assertRaises(Denied):
                self.session.record(seq, **change)
        safe = dict(response_read="no_bytes", connected_ms=2, written_ms=4)
        for delta in (dict(connected_ms=True), dict(written_ms=1), dict(written_ms=8),
                      dict(first_byte_ms=5), dict(body_ms=5), dict(response_read="private"),
                      dict(timeout_source="private", timeout_trigger="operation"), dict(address="private")):
            with self.subTest(delta=delta), self.assertRaisesRegex(Denied, "invalid_timing"):
                self.session.record(seq, delivery="unknown", reason="timeout", elapsed_ms=6,
                                    timing=safe | delta, limits={})
        for unsafe in (dict(private={}), dict(connect=dict(ms=1, source="private")),
                       dict(write=dict(ms=True, source="socket")),
                       dict(wait_response=dict(ms=1, data="private"))):
            with self.subTest(unsafe=unsafe), self.assertRaisesRegex(Denied, "invalid_limits"):
                self.session.record(seq, delivery="unknown", elapsed_ms=6, timing=safe, limits=unsafe)
        self.session.publish(self.session.snapshot((), ()), {}, terminal="blocked")
        before = self.journal.path.read_bytes()
        step, = self.journal.read_terminal("unit")["steps"]
        self.assertTrue({"phase", "elapsed_ms", "http_status", "timing", "limits"}.isdisjoint(step))
        self.assertEqual(before, self.journal.path.read_bytes())

    def test_parse_after_headers_is_not_a_delivery_failure(self):
        wire = Offline(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\nprivate")
        self.check_failure(wire, "parse_response", "invalid_json", "responded", 200)

    def reject_header_record(self, extra):
        with self.journal.transaction() as db:
            db.execute("""CREATE TRIGGER reject_record BEFORE UPDATE ON attempt_steps
                WHEN json_extract(CAST(NEW.summary AS TEXT),'$.delivery')='responded' """ + extra +
                       """ BEGIN SELECT RAISE(ABORT, 'private'); END""")

    def test_local_header_write_failure_retains_observed_status(self):
        self.reject_header_record("AND json_extract(CAST(NEW.summary AS TEXT),'$.outcome')!='failed'")
        step = self.check_failure(Offline(b"HTTP/1.1 429 Rate limited\r\n\r\n"),
                                  "record_response", "record_error", "responded", 429)
        self.assertIn("headers_ms", step["timing"])
        self.assertNotIn("timeout_trigger", step["timing"])

    def test_final_record_failure_keeps_body_completion(self):
        self.reject_header_record("AND json_extract(CAST(NEW.summary AS TEXT),'$.outcome')='response'")
        wire = Offline(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}")
        step = self.check_failure(wire, "record_response", "record_error", "responded", 200)
        self.assertIn("body_ms", step["timing"])

    def test_persistent_header_write_failure_leaves_conservative_evidence(self):
        self.reject_header_record("")
        code, step = self.failure(Offline(b"HTTP/1.1 429 Rate limited\r\n\r\n"))
        self.assertEqual((code, step["delivery"]), ("record_error", "unknown"))
        self.assertNotIn("http_status", step)
        self.assertNotIn("timing", step)
