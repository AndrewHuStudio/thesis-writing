"""Score frozen API responses against source-backed checks and report run metrics."""

import hashlib
import json
import math
import re
import statistics
import unicodedata

from run import APP, HERE, MODELS, WORK, write_json

WEIGHTS = {"n": 25, "s": 25, "t": 15, "u": 15, "structure": 10, "cost": 5, "speed": 5}
TABLE_CONTEXT_CHECKS = {
    "家具与设备类别", "装备清单原表头跨两列", "换气单位 次/h", "适用空态或静态", "识别续表",
}


def read(path):
    return json.loads(path.read_text("utf-8"))


def as_object(raw):
    if not raw:
        return {}, False
    try:
        data = json.loads(raw)
        return (data, True) if isinstance(data, dict) else ({}, False)
    except ValueError:
        start, end = raw.find("{"), raw.rfind("}")
        if 0 <= start < end:
            try:
                data = json.loads(raw[start:end + 1], strict=False)
                return (data, False) if isinstance(data, dict) else ({}, False)
            except ValueError:
                pass
    return {}, False


def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", text)
    return re.sub(r"\s+", " ", text)


def evidence_text(value):
    if isinstance(value, list):
        return " | ".join(evidence_text(v) for v in value)
    if isinstance(value, dict):
        unit = value.get("unit") or value.get("单位")
        number = value.get("value", value.get("数值"))
        if unit and isinstance(number, (int, float, str)):
            shortened = {k: v for k, v in value.items()
                         if k not in ("value", "unit", "数值", "单位")}
            return f"{evidence_text(shortened)} {number} {unit}"
        return ", ".join(f"{k}: {evidence_text(v)}" for k, v in value.items())
    return str(value) if value is not None else ""


def table_rows(value):
    if isinstance(value, dict):
        nested = [v for v in value.values() if isinstance(v, list)
                  and v and isinstance(v[0], (dict, list))]
        if nested:
            return [row for group in nested for row in table_rows(group)]
    if isinstance(value, list) and value and isinstance(value[0], (dict, list)):
        return [row for item in value for row in table_rows(item)]
    return [normalize(evidence_text(value))] if value else []


def usage_metrics(attempt, rates):
    usage = attempt.get("usage") or {}
    incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
    outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None:
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens")
    if not all(isinstance(v, int) and v >= 0 for v in (incoming, outgoing)):
        return None
    cache_for_estimate = min(cached or 0, incoming)
    est = ((incoming - cache_for_estimate) * rates["input"]
           + cache_for_estimate * rates["cached"] + outgoing * rates["output"]) / 1_000_000
    return {"input": incoming, "output": outgoing, "cache": cached, "est_usd": est}


def score_sample(sample, model, checks, overrides, fields):
    path = WORK / "raw" / sample["id"] / model / "result.json"
    exists = path.exists()
    result = read(path) if exists else {"attempts": [], "output": None}
    attempts, raw = result["attempts"], result["output"]
    actual, strict = as_object(raw)
    repaired_keys = {re.sub(r"\s+", "", k): v for k, v in actual.items()}
    rendered = normalize(evidence_text(repaired_keys) if actual else (raw or ""))
    rendered_rows = table_rows(repaired_keys.get("rows"))
    found = {}
    for kind, rules in checks.items():
        found[kind] = []
        for label, pattern in rules:
            text_candidates = rendered_rows if kind == "t" and label not in TABLE_CONTEXT_CHECKS else [rendered]
            match = next((m for item in text_candidates if (m := re.search(pattern, item, re.I))), None)
            key = (sample["id"], model, kind, label)
            override = overrides.get(key)
            passed = bool(raw) and (override["pass"] if override else bool(match))
            found[kind].append({
                "label": label, "pass": passed, "match": match.group()[:250] if match else None,
                "audit": override["evidence"] if override else None,
            })
    summary = actual.get("semantic_summary")
    exact_fields = len(set(actual) & fields) / len(fields)
    structure = .45 * strict + .45 * exact_fields + .1 * bool(isinstance(summary, str) and summary.strip())
    return {"id": sample["id"], "model": model, "response_available": bool(raw),
            "final": bool(raw) or len(attempts) >= 2 or
            (exists and attempts[-1]["status"] not in (None, 408, 429, 500, 502, 503, 504)),
            "input_sha256": result.get("input_sha256"), "attempts": attempts,
            "strict_json": strict, "recoverable_object": bool(actual), "exact_fields_fraction": exact_fields,
            "structure": structure, "checks": found}


def mean_ratio(rows, kind):
    if kind == "structure":
        return statistics.mean(r[kind] for r in rows)
    applicable = [r["checks"][kind] for r in rows if kind in r["checks"]]
    return statistics.mean(sum(c["pass"] for c in group) / len(group) for group in applicable)


def summarize(rows, rates):
    attempts = [a for row in rows for a in row["attempts"]]
    usage = [m for attempt in attempts if (m := usage_metrics(attempt, rates)) is not None]
    ok = [row for row in rows if row["response_available"]]
    delays = [sum(a["elapsed_s"] for a in row["attempts"]) for row in rows if row["final"]]
    ok_delays = [row["attempts"][-1]["elapsed_s"] for row in ok]
    counts = {"requests_completed": len(delays), "http_attempts": len(attempts),
              "successful_samples": len(ok), "strict_json": sum(row["strict_json"] for row in rows),
              "recoverable_objects": sum(row["recoverable_object"] for row in rows),
              "failed_attempts": sum(not a["ok"] for a in attempts),
              "finish_reasons": {str(x): sum(a["finish_reason"] == x for a in attempts)
                                 for x in sorted({a["finish_reason"] for a in attempts}, key=str)}}
    return {**counts, "quality": {kind: mean_ratio(rows, kind)
                                  for kind in ("n", "s", "t", "u", "structure")},
            "successful_median_s": statistics.median(ok_delays) if ok_delays else None,
            "successful_p90_s": sorted(ok_delays)[math.ceil(.9 * len(ok_delays)) - 1] if ok_delays else None,
            "attempt_total_s": sum(delays),
            "median_all_s": statistics.median(delays) if delays else None,
            "reported_token_attempts": len(usage),
            "reported_cache_attempts": sum(row["cache"] is not None for row in usage),
            "input_tokens": sum(row["input"] for row in usage) if usage else None,
            "output_tokens": sum(row["output"] for row in usage) if usage else None,
            "cached_tokens": sum(row["cache"] or 0 for row in usage) if usage else None,
            "provider_cost_values": [attempt["provider_cost"] for attempt in attempts
                                     if attempt["provider_cost"] is not None],
            "reported_usage_est_usd": sum(row["est_usd"] for row in usage) if usage else None}


def public_rates(pricing):
    result = {}
    for model in pricing["models"]:
        base = model["model_ratio"] * 2 * pricing["default_group_ratio"]
        result[model["model_name"]] = {
            "input": base, "output": base * model["completion_ratio"], "cached": base * model["cache_ratio"],
        }
    return result


def main():
    samples = read(WORK / "samples.json")
    checks = read(HERE / "checks.json")
    pricing = read(WORK / "pricing.json")
    override_file = HERE / "review.json"
    overrides = {(r["id"], r["model"], r["kind"], r["label"]): r
                 for r in (read(override_file) if override_file.exists() else [])}
    fields = {}
    for kind in ("drawing", "table"):
        prompt = (APP / f"prompts/knowledge/vlm_{kind}.md").read_text(encoding="utf-8")
        fields[kind] = set(re.findall(r"^- ([a-z_]+)：", prompt, re.M))
        if not fields[kind]:
            raise ValueError(f"Could not find output fields in {kind} prompt")
    rows = [score_sample(s, m, checks[s["id"]], overrides, fields[s["prompt"]])
            for s in samples for m in MODELS]
    for sample in samples:
        hashes = {r["input_sha256"] for r in rows if r["id"] == sample["id"] and r["input_sha256"]}
        if len(hashes) > 1:
            raise ValueError(f"Inputs were not identical: {sample['id']}")
    rates = public_rates(pricing)
    report = {model: summarize([row for row in rows if row["model"] == model], rates[model])
              for model in MODELS}
    def has_paired_usage(row):
        if not row["response_available"]:
            return False
        entry = usage_metrics(row["attempts"][-1], rates[row["model"]])
        return entry is not None and entry["cache"] is not None

    paired_ids = [sample["id"] for sample in samples
                  if all(has_paired_usage(row) for row in rows if row["id"] == sample["id"])]
    paired = {}
    for model in MODELS:
        selected = [row for row in rows if row["id"] in paired_ids and row["model"] == model]
        successful = [row["attempts"][-1] for row in selected]
        estimates = [usage_metrics(attempt, rates[model]) for attempt in successful]
        paired[model] = {
            "success_only_est_usd": sum(x["est_usd"] for x in estimates)
            if estimates and all(x is not None for x in estimates) else None,
            "median_s": statistics.median(x["elapsed_s"] for x in successful) if successful else None,
        }
    complete = all(row["final"] for row in rows)
    for info in report.values():
        info["weighted_quality_out_of_90"] = sum(info["quality"][k] * WEIGHTS[k] for k in info["quality"])
        info["weighted_cost_out_of_5"] = info["weighted_speed_out_of_5"] = None
        info["total_out_of_100"] = None
    if complete:
        paired_costs = {model: result["success_only_est_usd"] for model, result in paired.items()}
        eligible_cost = all(cost is not None and cost > 0 for cost in paired_costs.values())
        best = min(info["attempt_total_s"] for info in report.values())
        min_cost = min(paired_costs.values()) if eligible_cost else None
        for model, info in report.items():
            info["weighted_speed_out_of_5"] = 5 * best / info["attempt_total_s"]
            if eligible_cost:
                info["weighted_cost_out_of_5"] = 5 * min_cost / paired_costs[model]
                info["total_out_of_100"] = info["weighted_quality_out_of_90"] + info["weighted_speed_out_of_5"] + info["weighted_cost_out_of_5"]
    write_json(WORK / "evaluation.json", {
        "complete": complete, "weights": WEIGHTS, "public_usd_per_million": rates, "summary": report,
        "paired_success_sample_ids": paired_ids, "paired_success": paired,
        "checks_sha256": hashlib.sha256((HERE / "checks.json").read_bytes()).hexdigest(),
        "review_sha256": hashlib.sha256(override_file.read_bytes()).hexdigest() if override_file.exists() else None,
        "rows": rows,
    })
    for model, info in report.items():
        print(model, json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
