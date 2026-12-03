"""Bounded outpatient vocabulary for offline interpretation and type-level case retrieval."""

import re

from domain.inputs import DesignError, pair_key
from domain.topology_input import RELATIONS, rows


# These are design priors, not regulatory requirements.
TERMS = {
    "triage": ("预检分诊", "分诊室", "分诊", "导医"),
    "waiting": ("二次候诊", "候诊", "等候"),
    "consultation": ("诊察室", "诊室", "诊间"),
    "treatment": ("治疗", "处置", "换药"),
    "collection": ("采血", "抽血"),
    "laboratory": ("检验", "化验"),
    "reception": ("接待", "挂号", "门厅", "大厅"),
    "staff_support": ("医护工作", "医护", "医生办公室", "护士站"),
    "supply": ("洁物", "库房", "物资"),
    "used_supply": ("污物", "回收"),
    "pharmacy": ("药房", "取药"),
}
GROUP = {"triage": "公共服务", "waiting": "公共服务", "reception": "公共服务", "pharmacy": "公共服务",
         "consultation": "诊疗", "treatment": "诊疗", "staff_support": "诊疗",
         "collection": "检验", "laboratory": "检验", "supply": "后勤", "used_supply": "后勤"}
AFFINITY = {pair_key(a, b): (kind, score, basis) for a, b, kind, score, basis in (
    ("triage", "waiting", "near", .82, "分诊后候诊"),
    ("reception", "triage", "near", .85, "到达与分诊"),
    ("waiting", "consultation", "near", .84, "候诊后就诊"),
    ("consultation", "treatment", "near", .76, "诊疗衔接"),
    ("collection", "laboratory", "adjacent", .92, "标本交接"),
    ("staff_support", "treatment", "adjacent", .78, "医护工作联系"),
    ("used_supply", "supply", "separate", .94, "洁物与回收物品分流"),
)}


def role(room):
    code = room.get("type")
    if code in TERMS:
        return code
    name = room.get("name") or ""
    if not isinstance(name, str):
        raise DesignError("空间名称需要文本。")
    return next((key for key, words in TERMS.items() if any(w in name for w in words)), code or "unspecified")


def group(room):
    return room.get("group") or room.get("department") or GROUP.get(role(room), "未分组")


def room_modes(room):
    if room.get("modes"):
        return sorted(set(room["modes"]))
    return {"laboratory": ["staff", "clean_supply"], "staff_support": ["staff"],
            "supply": ["staff", "clean_supply"], "used_supply": ["staff", "used_supply"]}.get(
                role(room), ["patient", "staff"])


def matched_terms(text, table):
    """Prefer the longest non-overlapping name. 分诊室 contains the shorter word 诊室."""
    terms = sorted((k for k in table if k), key=lambda x: (-len(x), x))
    if not terms:
        return []
    return [m.group() for m in re.finditer("|".join(map(re.escape, terms)), text)]


def room_count(token):
    if token.isdigit():
        return int(token)
    digits = dict(zip("零一二三四五六七八九", range(10)))
    total, single = 0, 0
    for ch in token.replace("两", "二"):
        if ch in digits:
            single = digits[ch]
        else:
            total += (single or 1) * {"十": 10, "百": 100}[ch]
            single = 0
    return total + single


def case_patterns(cases, default_confidence=.85):
    """Discard all instance identity after mapping an observed edge to two types."""
    result = []
    for i, case in enumerate(cases):
        if not any(case.get(k) for k in ("nodes", "title", "name", "takeaway", "edges")):
            continue
        confidence = case.get("confidence", default_confidence)
        if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
            raise DesignError("案例可信度需要 0–1 的数值。")
        nodes = rows(case.get("nodes", []), "case.nodes")
        types = {n["id"]: role(n) for n in nodes if isinstance(n.get("id"), str) and n.get("kind", "room") == "room"}
        patterns = set()
        observed_types = set(types.values())
        observed_groups = {group(n) for n in nodes if n.get("id") in types}
        observations = []
        note = case.get("takeaway") or ""
        if not isinstance(note, str):
            raise DesignError("案例 takeaway 需要文本。")
        for line in re.split(r"[，。；;\n]", note):
            dictionary = {word: code for code, words in TERMS.items() for word in words}
            mentioned = {dictionary[word] for word in matched_terms(line, dictionary)}
            observed_types.update(mentioned)
            observed_groups.update(GROUP[t] for t in mentioned)
            if len(mentioned) != 2 or any(w in line for w in ("可能", "不宜", "不相邻", "不直接", "建议")):
                continue
            kind = next((v for k, v in (("经走廊", "via_corridor"), ("直接连通", "direct"), ("相邻", "adjacent"),
                                         ("邻近", "near"), ("分开", "separate")) if k in line), None)
            if kind:
                patterns.add((*sorted(mentioned), kind))
                observations.append(line.strip())
        for e in rows(case.get("edges", []), "case.edges"):
            pair = e.get("pair")
            if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(x, str) for x in pair):
                raise DesignError("案例连接需要两个空间 ID。")
            relation = e.get("relation") or {"access": "direct", "near": "near", "staff_door": "direct"}.get(e.get("kind"))
            if relation in RELATIONS - {"unknown"} and all(x in types for x in pair):
                patterns.add((*pair_key(*(types[x] for x in pair)), relation))
        result.append(dict(id=case.get("id") or f"case-{i+1}", title=case.get("title") or case.get("name"), confidence=confidence,
                           types=sorted(observed_types), groups=sorted(observed_groups), observations=observations,
                           patterns=sorted([list(p) for p in patterns]), note=case.get("takeaway"),
                           status="typed" if patterns else "descriptive"))
    return result


def interpret(data, text, rooms, *, initial, scoped=True):
    """Apply only recognizable edits. Ask about remaining clauses and ambiguous room references."""
    if not isinstance(text, str) or len(text) > 16000:
        raise DesignError("设计文本应为不超过 16000 字的字符串。")
    questions = []
    preferences = list(data.get("preferences", []))
    edits = []
    for clause in filter(None, re.split(r"[，,。；;\n]+", text.strip())):
        if any(w in clause for w in ("不要", "不需要", "取消分流", "无需", "不希望", "不集中", "不分离", "不分开")):
            questions.append(f"请明确“{clause}”需要撤销的偏好或关系。")
            continue
        if "诊室" in clause and ("集中" in clause or "组团" in clause):
            if "cluster_consultation" not in preferences:
                preferences.append("cluster_consultation")
            continue
        if all(w in clause for w in ("患者", "医护")) and any(w in clause for w in ("分离", "分流", "分开")):
            if "separate_flows" not in preferences:
                preferences.append("separate_flows")
            continue
        if "二次候诊" in clause and any(w in clause for w in ("增加", "添加", "增设")):
            if rooms and not scoped:
                continue  # The requirements agent owns inventory edits in an unscoped handoff.
            if not any(r.get("name") == "二次候诊空间" for r in rooms):
                rid = "secondary_waiting"
                while any(r.get("id") == rid for r in rooms):
                    rid += "_2"
                edits.append(dict(field="rooms", op="upsert", id=rid,
                                  value=dict(name="二次候诊空间", type="waiting", source="用户反馈")))
            continue
        relation = next((v for words, v in (
            (("不直连", "禁止直连", "取消直连", "撤销直连"), "forbid_direct"), (("分开", "隔离"), "separate"),
            (("经走廊", "通过走廊"), "via_corridor"), (("直连", "直接连通"), "direct"),
            (("相邻", "共墙"), "adjacent"), (("紧密", "靠近", "邻近"), "near"))
                         if any(x in clause for x in words)), None)
        if relation:
            names = {}
            for r in rooms:
                for word in (r["id"], r["name"], *TERMS.get(role(r), ())):
                    names.setdefault(word, set()).add(r["id"])
            targets = sorted({rid for word in matched_terms(clause, names) for rid in names[word]})
            if len(targets) == 2:
                pair = list(pair_key(*targets))
                edits.append(dict(field="rules", op="upsert", id="feedback-" + "-".join(pair),
                                  value=dict(pair=pair, relation=relation, source=clause,
                                             priority="hard" if "必须" in clause or "禁止" in clause else "soft")))
            else:
                questions.append(f"请指明“{clause}”涉及的两个空间实例 ID。")
            continue
        if initial and not rooms:
            found = False
            dictionary = {word: code for code, words in TERMS.items() for word in words}
            for term in matched_terms(clause, dictionary):
                code = dictionary[term]
                match = re.search(r"(\d+|[零一二两三四五六七八九十百]+)\s*(?:间|个|处)?\s*" + re.escape(term), clause)
                quantity = {}
                if match:
                    quantity = {"count": room_count(match.group(1))}
                edits.append(dict(field="rooms", op="upsert", id=code, value=dict(
                    type=code, name=term, source=clause, **quantity)))
                found = True
            if found:
                continue
        if "门诊" in clause and not rooms:
            data["intent"] = clause
        elif scoped or any(word in clause for word in ("流线", "动线", "衔接", "通道", "隔开", "连通")):
            questions.append(f"请补充“{clause}”对应的空间、关系或结构化修改。")
    if preferences:
        data["preferences"] = preferences
    return edits, questions


def initial_rooms():
    return [dict(id=code, name=name, type=code, kind="room", source="门诊初始假设")
            for code, name in (("triage", "分诊"), ("waiting", "候诊"), ("consultation", "诊室"))]
