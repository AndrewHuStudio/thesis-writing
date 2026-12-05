"""Produce source-linked design readings and candidate journeys from the confirmed upload."""

import re

from integrations import ai
from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from integrations.resources import ROOT
from tools.requirements_prompts import READ_BRIEF, READ_JOURNEY, build_prompt

NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
COORDS = re.compile(rf"[(（\[]\s*{NUMBER}\s*[,，]\s*{NUMBER}(?:\s*[,，]\s*{NUMBER})?\s*[)）\]]")
MASK = "〔坐标已省略〕"

def required_text(obj, key, limit):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise DesignError(f"请检查 {key} 的文字及长度。")
    return value.strip()


def checked_ids(step, key, available):
    values = step.get(key, [])
    if not isinstance(values, list) or any(not isinstance(v, str) or v not in available for v in values):
        raise DesignError(f"{key} 中只能使用本次清单中的编号。")
    return list(dict.fromkeys(values))


def candidate_paths(raw, spaces, entries):
    if not isinstance(raw, list) or len(raw) > 12:
        raise DesignError("paths 应为有依据的分支列表。")
    paths = []
    for branch in raw:
        if not isinstance(branch, dict):
            raise DesignError("缺少流线分支。")
        name = required_text(branch, "name", 120)
        steps = branch.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 40:
            raise DesignError("请列出分支的有序步骤。")
        sequence = []
        for index, raw_step in enumerate(steps, 1):
            if not isinstance(raw_step, dict):
                raise DesignError("流线步骤缺少活动名称。")
            step = dict(activity=required_text(raw_step, "activity", 180), stage_id=f"s{index}")
            for key, field, available in (("space_ids", "candidate_space_ids", spaces),
                                          ("entry_ids", "site_entry_ids", entries)):
                if key in raw_step and field in raw_step and raw_step[key] != raw_step[field]:
                    raise DesignError(f"同一步骤中的 {key} 与 {field} 引用不一致。")
                ids = checked_ids(raw_step, key if key in raw_step else field, available)
                if ids:
                    step[field] = ids
            previous = raw_step.get("same_as")
            if "same_instance_as" in raw_step:
                target = raw_step["same_instance_as"]
                prior = next((n for n, item in enumerate(sequence, 1) if item["stage_id"] == target), None)
                if prior is None or previous is not None and previous != prior:
                    raise DesignError("返回同一房间的步骤引用无效。")
                previous = prior
            if previous is not None:
                if type(previous) is not int or not 1 <= previous < index:
                    raise DesignError("same_as 必须指向本分支内更早的步骤。")
                origin = sequence[previous - 1]
                prior_rooms = origin.get("candidate_space_ids", [])
                rooms = step.get("candidate_space_ids", [])
                if rooms and prior_rooms and not set(rooms).intersection(prior_rooms):
                    raise DesignError("返回同一房间的候选编号与前次就诊矛盾。")
                step["same_instance_as"] = origin["stage_id"]
            sequence.append(step)
        paths.append(dict(name=name, steps=sequence))
    return paths


def checked_findings(raw, data):
    items = raw.get("findings")
    if not isinstance(items, list) or not 1 <= len(items) <= len(data["focus"]) + 8:
        raise DesignError("请返回精简且有原文依据的 findings。")
    focus, sources = set(data["focus"]), data["sources"]
    flow = data["phase"] == "使用流线"
    findings, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise DesignError("发现项缺少原文或解读。")
        ref = required_text(item, "source", 64)
        quote = required_text(item, "quote", 420)
        if ref not in sources or MASK in quote or quote not in sources[ref]:
            raise DesignError(f"请从原文定位 {ref[:64]} 逐字引用一段连续文字。")
        finding = dict(source=ref, quote=quote, title=required_text(item, "title", 100),
                       reading=required_text(item, "reading", 640))
        question = item.get("question")
        if question not in (None, ""):
            finding["question"] = required_text(item, "question", 320)
        if flow:
            if ref not in focus or ref in seen:
                raise DesignError("每个指定流线段落须且仅可解读一次。")
            finding["paths"] = candidate_paths(item.get("paths"), data["spaces"], data["entries"])
            if not finding["paths"] and not finding.get("question"):
                raise DesignError("流线步骤缺失时请明确待确认问题。")
        seen.add(ref)
        findings.append(finding)
    missing = focus - seen
    if missing:
        raise DesignError("请补全指定原文：" + "、".join(sorted(missing)))
    return findings


def discovered_journeys(raw, sources):
    rows = raw.get("journeys", [])
    if not isinstance(rows, list) or len(rows) > len(sources):
        raise DesignError("请按原文段落列出待解读流线。")
    routes = {}
    for item in rows:
        if not isinstance(item, dict):
            raise DesignError("候选流线缺少原文。")
        ref = required_text(item, "source", 64)
        quote = required_text(item, "quote", 420)
        if ref not in sources or MASK in quote or quote not in sources[ref]:
            raise DesignError("新识别的流线必须附上该段原文的连续引句。")
        routes[ref] = dict(name=required_text(item, "name", 120), source=ref, quote=quote, instructions=sources[ref])
    return routes


class UnverifiedReading(DesignError):
    """One requested reading could not be decoded or checked against its source."""


def read_batch(config, data, label, report):
    task = READ_JOURNEY if data["phase"] == "使用流线" else READ_BRIEF
    instruction = build_prompt(task)
    for attempt in range(2):
        try:
            raw = ai.ask_json(config, instruction, data, structured_brief=True)
        except ai.InvalidModelJSON as exc:
            reason = str(exc)
        except DesignError as exc:
            raise DesignError(f"{label}：{exc}") from None
        else:
            try:
                findings = checked_findings(raw, data)
                discovered = discovered_journeys(raw, data["sources"]) if data["discover_journeys"] else {}
                return findings, discovered
            except DesignError as exc:
                reason = str(exc)
                if not attempt and data["phase"] == "使用流线":
                    data["previous_reply_to_correct"] = raw
        if attempt:
            raise UnverifiedReading(f"{label}：{reason}")
        data["validation_feedback"] = reason + " 请只输出一个完整 JSON 对象，精简解读，保留原文规定的分支和步骤。"
        if report:
            report(f"{label}第一次回复未通过核对，正在重试。{reason}")


def interpret_upload(sources, draft=None, report=None, *, start_tool=None, on_verified=None,
                     checkpoint=None, on_checkpoint=None, source_sha256=None):
    config = ai.api_config(ROOT)
    excerpts = {ref: COORDS.sub(MASK, line) for ref, line in sources.items() if line.strip()}
    if not excerpts or sum(len(ref) + len(t) for ref, t in excerpts.items()) > 64000:
        raise DesignError("需求解读需要可读文字，每次最多支持 64,000 字符原文；请分段提交。")
    spaces = {s["id"]: s["name"] for s in draft["spaces"]} if draft else {}
    entries = {e["id"]: e["name"] for e in draft["site"]["entries"]
               if e.get("ref")} if draft else {}
    relations = [r["source"] for r in draft["relations"]] if draft else []
    routes = {r["source"]: r["name"] for r in draft["route_tasks"]} if draft else {}
    identity = dict(version="brief_reading.v1", model=config[2], source_sha256=source_sha256 or fingerprint(sources),
                    input_version=fingerprint([excerpts, spaces, entries, relations, routes]))
    saved = {}
    if (isinstance(checkpoint, dict) and isinstance(checkpoint.get("batches"), list) and
            all(checkpoint.get(k) == v for k, v in identity.items())):
        saved = {batch["key"]: batch for batch in checkpoint["batches"] if isinstance(batch, dict)
                 and isinstance(batch.get("key"), str) and isinstance(batch.get("findings"), list)}
    batches, readings = [], []
    discovered = {}

    def checked_batch(data, label):
        key = fingerprint(data)
        cached = saved.get(key)
        if cached is not None:
            try:
                findings = checked_findings(cached, data)
                extra = discovered_journeys(cached, data["sources"]) if data["discover_journeys"] else {}
            except (DesignError, TypeError, KeyError):
                cached = None
        if cached is None:
            findings, extra = read_batch(config, data, label, report)
        batch = dict(key=key, phase=data["phase"], focus=data["focus"], findings=findings, journeys=list(extra.values()))
        batches.append(batch)
        readings.extend(findings)
        if on_verified and cached is None:
            on_verified(config[2], findings)
        if on_checkpoint:
            # A second interruption may occur before the loop reaches a later saved batch.
            combined = dict(saved)
            combined.update((row["key"], row) for row in batches)
            kept = list(combined.values())
            on_checkpoint(dict(identity, partial=True, batches=kept,
                               findings=[finding for row in kept for finding in row.get("findings", [])]))
        if report:
            verb = "已复核并沿用" if cached is not None else "已核对"
            report(f"{verb} {len(findings)} 项{data['phase']}解读及原文出处。")
        return extra

    for start in range(0, max(len(relations), 1), 5):
        data = dict(phase="空间需求", focus=relations[start:start + 5], sources=excerpts, spaces=spaces,
                    entries=entries, discover_journeys=start == 0)
        if start == 0:
            data["known_journeys"] = list(routes)
        if report:
            report(f"{config[2]} · 解读空间需求")
        extra = checked_batch(data, "空间需求")
        for ref, route in extra.items():
            if ref not in routes:
                discovered[ref] = dict(route, instructions=sources[ref])
                routes[ref] = route["name"]

    failures = []
    if routes and start_tool:
        start_tool("interpret_journeys")
    for index, (ref, name) in enumerate(routes.items(), 1):
        label = f"流线 {index}/{len(routes)} · {name}（{ref}）"
        if report:
            report(label)
        data = dict(phase="使用流线", focus=[ref], sources={ref: excerpts[ref]}, spaces=spaces,
                    entries=entries, discover_journeys=False)
        try:
            checked_batch(data, label)
        except UnverifiedReading as exc:
            failures.append(str(exc))
            if report:
                report(str(exc))
            continue
    if failures:
        raise DesignError("\n".join(failures))
    return dict(identity, findings=readings, discovered_journeys=list(discovered.values()), partial=False)


def apply_floor_analysis(draft, analysis):
    routes = {f["source"]: f for f in analysis["findings"] if "paths" in f}
    draft["route_tasks"].extend(dict(row) for row in analysis["discovered_journeys"])
    for route in draft["route_tasks"]:
        paths = routes[route["source"]]["paths"]
        route.update(paths=paths, binding_status="candidate_stages" if paths else "requires_interpretation")
    draft["agent_analysis"] = analysis
