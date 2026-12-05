"""Loopback transport. Each page and request stays bound to its release."""
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = r"[a-f0-9]{16}"


def health(folder):
    proc = subprocess.run([sys.executable, "-I", "-B", str(folder / "api.py")],
                          input='{"protocol":1,"operation":"health"}', text=True,
                          capture_output=True, check=True, timeout=5)
    result = json.loads(proc.stdout)
    if result != {"protocol": 1, "status": "ready"}:
        raise ValueError("Incompatible backend response")
    return result


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        try:
            active = (ROOT / "active").read_text().strip()
            if not re.fullmatch(VERSION, active):
                raise ValueError("Invalid active release")
            if self.path == "/":
                self.send_response(302)
                self.send_header("Location", f"/release/{active}/")
                self.end_headers()
                return
            if self.path == "/active":
                content, mime = json.dumps(active).encode(), "application/json"
            else:
                match = re.fullmatch(f"/release/({VERSION})/(health)?", self.path)
                if not match:
                    self.send_error(404)
                    return
                folder = ROOT / "releases" / match[1]
                if match[2]:
                    content, mime = json.dumps(health(folder)).encode(), "application/json"
                else:
                    content, mime = (folder / "index.html").read_bytes(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.send_error(503, "Release unavailable")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        def stop_on_disconnect():
            sys.stdin.buffer.read()
            server.shutdown()

        threading.Thread(target=stop_on_disconnect, daemon=True).start()
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
