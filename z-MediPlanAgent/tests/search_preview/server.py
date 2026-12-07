"""Run the MediPlan search preview on this computer."""

import argparse
from contextlib import closing
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from time import monotonic
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from core.tools import ToolError
from knowledge.retrieval.index import DEFAULT_DB, DEFAULT_PROCESSED, IndexUnavailable, active_manifest, open_index
from knowledge.retrieval.search import KINDS
from knowledge.service import KnowledgeService
from tools.web_search import search_external_cases

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
SOURCES = {"local", "web"}
ASSET = re.compile(r"(?:figures/[^\\]+\.png|metadata/cache/sources/[a-f0-9]{64}/source\.pdf)\Z")
KNOWLEDGE = KnowledgeService()


@lru_cache(maxsize=12)
def example(bucket, source, query, kind, site):
    return perform_search(source, query, kind, site)


def perform_search(source, query, kind, site):
    if source == "local":
        return KNOWLEDGE.search(query, kind=kind or None, limit=5)
    return search_external_cases({"query": query, "site": site, "include_content": True, "limit": 5})


def resolve_asset(relative):
    if not ASSET.fullmatch(relative):
        return None
    root = DEFAULT_PROCESSED.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    return target


class PreviewHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, code, content_type, length):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.respond(code, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def send_asset(self, target, content_type):
        with target.open("rb") as source:
            self.respond(200, content_type, target.stat().st_size)
            shutil.copyfileobj(source, self.wfile)

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.send_json({"status": "unavailable"}, 403)
            return
        request = urlsplit(self.path)
        if request.path in STATIC:
            name, content_type = STATIC[request.path]
            self.send_asset(HERE / name, content_type)
            return
        if self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            self.send_json({"status": "unavailable"}, 403)
            return
        try:
            self.route(request.path, parse_qs(request.query, max_num_fields=10))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ToolError as error:
            self.send_json({"status": "invalid_input", "error_code": error.code}, 400)
        except ValueError:
            self.send_json({"status": "invalid_input"}, 400)
        except (OSError, sqlite3.Error):
            self.send_json({"status": "unavailable"}, 503)

    def route(self, path, values):
        def value(name):
            return values.get(name, [""])[0].strip()

        if path == "/api/index":
            try:
                with closing(open_index(DEFAULT_DB)) as db:
                    meta = active_manifest(db)
                self.send_json({"status": "ok", "records": meta["records"],
                                "generation": meta["generation"], "kinds": meta["kinds"]})
            except (IndexUnavailable, sqlite3.Error):
                self.send_json({"status": "unavailable"})
        elif path == "/api/evidence":
            record, generation, page = value("record"), value("generation"), value("page")
            if not record or len(record) > 200 or (page and (not page.isascii() or not page.isdecimal() or len(page) > 5)):
                raise ValueError
            self.send_json(KNOWLEDGE.read_evidence(record, page=int(page) if page else None,
                                                   index_generation=generation or None))
        elif path == "/evidence-file":
            target = resolve_asset(value("path"))
            if target is None:
                self.send_json({"status": "no_match"}, 404)
                return
            self.send_asset(target, "image/png" if target.suffix == ".png" else "application/pdf")
        elif path.removeprefix("/api/search/") in SOURCES and path.startswith("/api/search/"):
            source = path.rsplit("/", 1)[1]
            query, kind, site = value("q"), value("kind"), value("site")
            if not query or len(query) > 300 or (kind and kind not in KINDS) or len(site) > 300:
                raise ValueError
            start = monotonic()
            if value("example") == "1":
                result = example(int(start / 300), source, query, kind, site)
            else:
                result = perform_search(source, query, kind, site)
            self.send_json({**result, "query": query, "elapsed_ms": round((monotonic() - start) * 1000)})
        else:
            self.send_json({"status": "no_match"}, 404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), PreviewHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
