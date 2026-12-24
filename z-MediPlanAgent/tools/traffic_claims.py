"""Only structured, witnessed facts can become delivery assertions."""

import re
from core.tools import ToolError
from layout_engine.openings import common


def assertions(text, g, plan=None):
    verified = []
    for clause in re.split("[。；;\\n]", text):
        rooms = list(
            dict.fromkeys(k for k in re.findall(r"[A-Za-z]+[0-9]+", clause) if k in g["nodes"])
        )
        if len(rooms) == 1 and re.search("承担候诊分配|作为分配候诊|设为分配候诊|承担分配", clause):
            key = rooms[0]
            node = g["nodes"][key]
            service = {
                e["b"]: e["id"]
                for e in g["relations"]
                if e["a"] == key and e["type"] == "serves" and e["level"] == "must"
            }
            if not node.get("distribution") or not node.get("transit") or len(service) < 2:
                raise ToolError("unsupported_claim", clause + " 未声明可穿行的分配节点和服务范围")
            verified.extend(service.values())
        if len(rooms) != 2:
            continue
        a, b = rooms
        pair = {a, b}
        relations = [e for e in g["relations"] if {e["a"], e["b"]} == pair and e["level"] == "must"]

        def require(types, valid=True):
            witnesses = [e["id"] for e in relations if e["type"] in types]
            if not valid or not witnesses:
                raise ToolError("unsupported_claim", clause + " 请纠正矛盾或在图中明确提交并重新核验。")
            verified.extend(witnesses)

        if re.search("分属不同|已拆分|不同单元|不同组团", clause):
            require({"different_group"}, g["nodes"][a]["group"] != g["nodes"][b]["group"])
        if re.search("不共墙|无共墙", clause):
            require({"no_wall"}, not plan or not common(plan["boxes"][a], plan["boxes"][b]))
        elif "共墙" in clause:
            require({"wall", "door", "open", "window"})
        if re.search("不得直通|不直通|不开门|无直连", clause):
            require({"no_door", "no_wall"})
        elif re.search("已直连|直接开门|直通门", clause):
            require({"door", "open"})
    return sorted(set(verified))


def commitments(intent, check):
    facts = []
    for entry in intent["claims"]:
        if entry["id"] not in check["verified"]:
            raise ToolError("unverified_claim", entry["id"])
        facts.append(entry | dict(realized=True))
    for e in intent["review"]:
        if e["action"] == "adopt" and not set(e["relations"]) <= set(check["verified"]):
            raise ToolError("unverified_prediction", str(e))
    return facts
