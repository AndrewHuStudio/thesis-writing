"""Reproducible APIYI image benchmark. Use the project .env or process environment."""

import argparse
import base64
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2]
WORK = APP / "workspace/acceptance/vlm-model-selection"
MODELS = ["gemini-3.8-flash", "gemini-4-carbon", "qwen4-max"]
PARAMS = {"stream": False, "max_tokens": 16384, "reasoning_effort": "medium"}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def connection():
    values = {**dotenv_values(APP.parent / ".env"), **dotenv_values(APP / ".env"), **os.environ}
    base, key = values.get("APIYI_BASE_URL"), values.get("APIYI_API_KEY")
    if not base or not key:
        raise ValueError("Set APIYI_BASE_URL and APIYI_API_KEY for model calls")
    base = base.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    url = urlsplit(base)
    if url.scheme != "https" or url.username or url.password or url.query or url.fragment:
        raise ValueError("APIYI_BASE_URL must be HTTPS without embedded credentials")
    return base, key


def image_part(data, mime="image/png"):
    encoded = base64.b64encode(data).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}


def request(base, key, model, payload, timeout=(20, 120)):
    """Send one multimodal completion and return sanitized evidence."""
    stamp = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    response, body, raw, failure = None, None, None, None
    try:
        response = requests.post(
            base + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={**payload, "model": model},
            timeout=timeout,
            allow_redirects=False,
        )
        raw = response.text.replace(key, "[REDACTED]")
        try:
            body = json.loads(raw)
        except ValueError:
            failure = "non_json_http_body"
    except requests.RequestException as error:
        failure = type(error).__name__
    status = response.status_code if response is not None else None
    body = body if isinstance(body, dict) else {}
    choices = body.get("choices") or []
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    message = choice.get("message")
    output = message.get("content") if isinstance(message, dict) else None
    ok = status == 200 and isinstance(output, str) and bool(output.strip())
    record = {
        "started_utc": stamp, "elapsed_s": round(time.perf_counter() - start, 3), "status": status,
        "ok": ok, "failure": failure or (None if ok else "http_or_missing_content"),
        "response_model": body.get("model"), "response_id": body.get("id"),
        "usage": body.get("usage"), "finish_reason": choice.get("finish_reason"),
        "provider_cost": body.get("cost", body.get("total_cost")),
    }
    if response is not None and response.headers.get("x-shellapi-request-id"):
        record["request_id"] = response.headers["x-shellapi-request-id"]
    return record, output if ok else None, raw


def submit(base, key, model, payload, ID, input_hash):
    folder = WORK / "raw" / ID / model
    events = []
    for attempt in range(1, 3):
        record, output, raw = request(base, key, model, payload)
        if raw is not None:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"attempt-{attempt}.body").write_bytes(raw.encode("utf-8"))
        events.append(record)
        write_json(folder / "result.json", {
            "sample": ID, "model": model, "input_sha256": input_hash,
            "attempts": events, "output": output,
        })
        status = record["status"]
        print(f"{ID} {model} {status} {record['elapsed_s']:.1f}s {record['finish_reason']}", flush=True)
        if record["ok"] or (status is not None and status not in {408, 429, 500, 502, 503, 504}):
            break
        if attempt == 1:
            time.sleep(4)


def probe_payload():
    from PIL import Image, ImageDraw, ImageFont

    phrase = "Z7K4Q"
    image = Image.new("RGB", (512, 240), "white")
    font = ImageFont.load_default(size=82)
    ImageDraw.Draw(image).text((44, 54), phrase, font=font, fill="black")
    png = BytesIO()
    image.save(png, format="PNG")
    data = png.getvalue()
    (WORK / "probe.png").write_bytes(data)
    return {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "Transcribe the five characters printed in this image. Output only those characters."},
        image_part(data),
    ]}], **PARAMS}


def payload_for(sample, prompts):
    parts = [{"type": "text", "text": sample["context"]}]
    for asset in sample["images"]:
        data = (WORK / asset["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != asset["sha256"]:
            raise ValueError(f"Image changed: {asset['file']}")
        parts.append({"type": "text", "text": asset["label"]})
        parts.append(image_part(data))
    return {"messages": [
        {"role": "system", "content": prompts[sample["prompt"]]},
        {"role": "user", "content": parts},
    ], **PARAMS}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def snapshot_pricing(host):
    endpoint = f"https://{host}/api/pricing"
    response = requests.get(endpoint, timeout=20, allow_redirects=False)
    response.raise_for_status()
    catalog = response.json()
    write_json(WORK / "pricing.json", {
        "url": endpoint, "fetched_utc": datetime.now(timezone.utc).isoformat(),
        "default_group_ratio": catalog["group_ratio"]["default"],
        "models": [entry for entry in catalog["data"] if entry.get("model_name") in MODELS],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 10))
    parser.add_argument("--sample", action="append", default=[])
    parser.add_argument("--model", action="append", choices=MODELS, default=[])
    args = parser.parse_args()
    models = args.model or MODELS
    base, key = connection()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.probe:
        response = requests.get(base + "/models", headers={"Authorization": f"Bearer {key}"},
                                timeout=25, allow_redirects=False)
        response.raise_for_status()
        entries = [entry for entry in response.json()["data"] if entry["id"] in models]
        write_json(WORK / "model-list.json", {"host": urlsplit(base).hostname, "entries": entries})
        if not (WORK / "pricing.json").exists():
            snapshot_pricing(urlsplit(base).netloc)
        items = [("probe", probe_payload())]
    else:
        prompts = {kind: (APP / f"prompts/knowledge/vlm_{kind}.md").read_text(encoding="utf-8")
                   for kind in ("drawing", "table")}
        samples = json.loads((WORK / "samples.json").read_text(encoding="utf-8"))
        missing = set(args.sample) - {sample["id"] for sample in samples}
        if missing:
            parser.error(f"Unknown sample IDs: {sorted(missing)}")
        items = [(sample["id"], payload_for(sample, prompts)) for sample in samples
                 if not args.sample or sample["id"] in args.sample]
        protocol = {"host": urlsplit(base).hostname, "parameters": PARAMS,
                    "prompts": {kind: digest(prompt) for kind, prompt in prompts.items()}}
        existing_protocol = WORK / "protocol.json"
        if existing_protocol.exists() and json.loads(existing_protocol.read_text("utf-8")) != protocol:
            raise ValueError("Protocol changed; preserve the current workspace under a different run directory")
        write_json(existing_protocol, protocol)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = []
        for i, (ID, payload) in enumerate(items):
            signature = digest(payload)
            for model in models[i % len(models):] + models[:i % len(models)]:
                result = WORK / "raw" / ID / model / "result.json"
                if result.exists():
                    previous = json.loads(result.read_text("utf-8"))
                    if previous["input_sha256"] != signature:
                        raise ValueError(f"Input changed for {ID}; preserve this run")
                    continue
                futures.append(executor.submit(submit, base, key, model, payload, ID, signature))
        for future in futures:
            future.result()


if __name__ == "__main__":
    main()
