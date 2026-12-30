"""Run MinerU locally and checkpoint validated PDF page ranges."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from filelock import FileLock

from .source import Source, atomic_write


def read_bundle(path: Path, first: int, last: int) -> tuple[list[dict], str]:
    with ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BadZipFile(f"CRC mismatch: {bad}")
        pages = json.loads(archive.read("structured_content.json"))["pages"]
        markdown = archive.read("markdown.md").decode("utf-8")
    indices = [page["page_idx"] + 1 for page in pages]
    if indices != list(range(first, last + 1)):
        raise ValueError(f"invalid page coverage: {indices}")
    if any(not isinstance(page["blocks"], list) for page in pages):
        raise ValueError("invalid structured blocks")
    return pages, markdown


class LocalParser:
    def __init__(self, executable: Path, home: Path, cache: Path, timeout: int):
        self.executable = executable.resolve(strict=True)
        self.cache = cache
        self.timeout = timeout
        self.env = {
            **os.environ,
            "MINERU_HOME": str(home.resolve()),
            "MINERU_CONFIG": str(home.resolve() / "config.yaml"),
            "MINERU_MODEL_SOURCE": "local",
            "MINERU_MODEL_SMALL_BACKEND": "onnx",
            "MINERU_MODEL_VLM_ENGINE": "llama-cpp",
            "MINERU_TELEMETRY_DISABLED": "1",
            "PYTHONUTF8": "1",
        }
        # Remote VLM configuration takes priority over the local engine in MinerU.
        for name in tuple(self.env):
            if name in {"MINERU_MODEL_VLM_SERVER_URL", "MINERU_VL_API_URL", "MINERU_API_URL"} or name.startswith(
                "MINERU_LLM_AIDED_"
            ):
                self.env.pop(name)
        config = home / "config.yaml"
        if config.exists():
            text = config.read_text(encoding="utf-8")
            if "server_url:" in text or "llm_aided:" in text:
                raise ValueError("dedicated MinerU config must use local inference")
        version_cli = self.executable.with_name("mineru.exe" if os.name == "nt" else "mineru")
        version = subprocess.run(
            [str(version_cli), "version", "--json"], env=self.env, capture_output=True,
            check=True, timeout=30,
        )
        self.engine = json.loads(version.stdout)
        manifests = sorted((home / "models").glob("*/.mineru_files.json"))
        manifests += sorted((home / "models").glob("*/.mineru_complete"))
        self.engine["manifests"] = {
            path.relative_to(home).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in manifests
        }
        self.key = hashlib.sha256(json.dumps(self.engine, sort_keys=True).encode()).hexdigest()[:20]

    def verify_models(self):
        subprocess.run(
            [str(self.executable), "models", "verify", "--tier", "standard"],
            env=self.env, check=True, timeout=60,
        )

    def parse(
        self, source: Source, frozen: Path, batch_size: int, retry: int, logs: Path,
    ) -> tuple[list[dict], str, list[dict]]:
        bundle_dir = self.cache / source.sha256 / self.key / source.tier
        bundle_dir.mkdir(parents=True, exist_ok=True)
        logs.mkdir(parents=True, exist_ok=True)
        pages, markdown, failures = [], [], []
        with FileLock(str(bundle_dir / ".lock")):
            for first in range(1, source.pages + 1, batch_size):
                last = min(first + batch_size - 1, source.pages)
                for result in self._range(source, frozen, first, last, retry, bundle_dir, logs):
                    if isinstance(result, dict):
                        failures.append(result)
                    else:
                        parsed, text = result
                        pages.extend(parsed)
                        markdown.append(text)
        return pages, "\n\n".join(markdown), failures

    def _range(self, source, frozen, first, last, retry, bundle_dir, logs):
        label = f"{first:05d}-{last:05d}"
        bundle = bundle_dir / f"{label}.zip"
        split = bundle.with_suffix(".split")
        if split.exists() and first != last:
            yield from self._split(source, frozen, first, last, retry, bundle_dir, logs)
            return
        if bundle.exists():
            try:
                yield read_bundle(bundle, first, last)
                return
            except (BadZipFile, OSError, KeyError, ValueError, TypeError):
                pass
        log_path = logs / f"{source.document_id}-{source.sha256[:12]}-{label}.log"
        failure = ""
        for attempt in range(1 + retry):
            with TemporaryDirectory(dir=bundle_dir) as working:
                staging = Path(working) / "batch.zip"
                with log_path.open("ab") as log:
                    log.write(f"\nAttempt {attempt + 1}: {source.tier}, pages {first}-{last}\n".encode())
                    log.flush()
                    command = [
                        str(self.executable), "parse", str(frozen), "-o", str(staging),
                        "--tier", source.tier, "--pages", f"{first}-{last}", "--format", "zip",
                    ]
                    try:
                        subprocess.run(
                            command, env=self.env, stdout=log, stderr=subprocess.STDOUT,
                            check=True, timeout=self.timeout,
                        )
                        result = read_bundle(staging, first, last)
                        staging.replace(bundle)
                    except (subprocess.SubprocessError, BadZipFile, OSError, KeyError, ValueError, TypeError) as exc:
                        failure = str(exc)
                        log.write((failure + "\n").encode())
                        continue
                print(f"{source.relative_path} {first}-{last}/{source.pages} {source.tier}", flush=True)
                yield result
                return
        if first == last:
            yield {"page": first, "reason": "parse_failed", "error": failure, "log": str(log_path)}
            return
        atomic_write(split, b"")
        yield from self._split(source, frozen, first, last, retry, bundle_dir, logs)

    def _split(self, source, frozen, first, last, retry, bundle_dir, logs):
        middle = (first + last) // 2
        yield from self._range(source, frozen, first, middle, retry, bundle_dir, logs)
        yield from self._range(source, frozen, middle + 1, last, retry, bundle_dir, logs)
