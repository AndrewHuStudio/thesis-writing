"""A direct, real model/tool contract probe. No organization or floor is published."""

import json
import sys
from time import perf_counter
from jsonschema import validate, ValidationError
import networkx as nx
from core.model import ApiyiModel, ModelError
from core.observability import settings
from core.tools import Tool, object_schema
from core.workspace import ACCEPTANCE
from tools.traffic_intent import decode_graph, FIELDS
from layout_engine.orthogonal import embed
from .run import frozen


def probe(folder):
    folder.mkdir()
    m = ApiyiModel.from_agent_config(settings(None))
    for key in sys.argv[3:] or ("B", "G", "J"):
        rooms = {k: v for k, v in frozen("M")["rooms"].items() if v["service"] == key}
        assert rooms

        def run(a):
            g, s = decode_graph(a, dict(rooms=rooms), True)
            from tools.clinical import counters, conditions

            windows = counters(conditions(frozen("M"), [], "capacity")) & set(rooms)
            if windows != {e["b"] for e in g["relations"] if e["type"] == "window"}:
                raise ValueError(f"患者窗口仅有 {sorted(windows)}，其他为实际门")
            for e in g["relations"]:
                if (
                    e["type"] in {"door", "open"}
                    and "patient" in e["roles"]
                    and windows & {e["a"], e["b"]}
                ):
                    raise ValueError("禁止患者实体门进入柜台 " + e["id"])
            for node, v in g["nodes"].items():
                if (
                    "医护" in v["name"]
                    and v["kind"] == "traffic"
                    and any(
                        "patient" in e["roles"]
                        and node in (e["a"], e["b"])
                        and e["type"] in ("door", "open", "interface")
                        for e in g["relations"]
                    )
                ):
                    raise ValueError(node + " 医护专用交通不得开放患者门")
            r = embed(
                g, s, dict(size=[30, 30], envelope=True, workers=8, first=True), budget=4, attempts=4
            )
            if r["status"] == "verified":
                check = r["check"]
                for who in ("patient", "staff"):
                    net = nx.Graph(check["access"][who])
                    gates = {k for k in net if k.startswith("@")}
                    for k in rooms:
                        if who == "patient" and k not in net:
                            continue
                        allowed = net.subgraph(
                            {t for t, v in g["nodes"].items() if v.get("transit")} | {k} | gates
                        )
                        if k not in allowed or not any(nx.has_path(allowed, key, k) for key in gates):
                            raise ValueError(f"{who} 到 {k} 缺乏独立通路，不能穿越功能房")
            return dict(graph=g, sizes=s, result=r)

        tool = Tool("test_traffic", "提交单科交通图并实排", object_schema(**FIELDS), run)
        user = """独立提出这个门诊科室的交通图并调用test_traffic。groups的id是单元名，rooms、waiting、distribution分别填全部房号、候诊房号、承担分配的候诊房号，空格分隔，无填空串。through另填可穿行的候诊房号。distribution仅填直接分配到两个及以上患者门的候诊，必须至少有两个serves对象。窗口不能穿行，不计入分配门。只有一个患者门加窗口的开敞候诊填through，distribution留空串。hubs按需加通道，group用该单元名，id另起，面积上下限和净短边单位米。links逐组填唯一id、起点a、targets空格分隔、依据basis。patient是医患门，work是医护门，open开敞，serves从候诊到服务房间不代表门，window从候诊到柜台只服务不通行。entrances用main和按需staff，node为内部节点。入口均在西侧。整个单科只提交一个group，rooms使用提供的所有房号，如"X01 X02 X03"。entrances的node和links两端必须是房号或hubs已定义ID，不得写入口名。different_path只用于两个均患者可达的房间不共用直接分配空间，不用于工作房。核实诊室服务、控制室工作联系或取药窗口与药库调剂。
每个门都必须有实体共墙。上轮出现单个工作房直通所有诊室导致面积比例和共墙无解，不要用功能房充当后廊。工作房可经交通或候诊的staff权限到达，只给有实际需求的功能房对增加work。serves必须另有患者通行链或发药窗口；不得自连。控制室到机房用work，不用患者窗口。药库调剂及取药工作侧均应有医护接入，窗口不通行。不得虚构分流约束。每个房间都要接上交通，工作和患者入口分设时独立核对两套网。"""
        records = []
        user += "只用必要的门。禁止重复提交同一对工作门。staff是入口名，工作门mode必须为work。检查室不作患者窗口。所有属于医护的房间必须直接接可通行的交通节点或分配候诊，不能把阅片或调剂当走廊。患者用门逐组接入诊室、机房等，serves另列。不要把无关的房间全相连。"
        user += (
            "本次为人机交接，研究者给定业务范围，空间组织与门表由你提交。"
            + {
                "B": "内科仅B01至08，B01负责等候和向其余患者房分配。B08为工作目的地，可开向候诊的专用门，无穿行。无强制后廊，不要求B08接所有诊室。",
                "G": "G01服务G02、G04、G06、G07、G08。G03和G05分别控制G02和G04，应工作直通。控制和阅片需医护通道，阅片无需直连检查室。",
                "J": "J01候药，服务J02取药窗口和J05咨询。J02取药与J03调剂工作直连，J03和J04药库供应直连。三者应均靠医护交通。",
            }[key]
            + "优先简洁表达，别添加无业务依据的节点和门，使用空格分组 targets。新通道短边至少2.4米。"
        )
        msgs = [
            dict(
                role="user",
                content=user + json.dumps({k: v["name"] for k, v in rooms.items()}, ensure_ascii=False),
            )
        ]
        if key == "J" and (folder.parent / "real3e" / "J-0.json").is_file():
            source = folder.parent / "real3e" / "J-0.json"
            previous = json.loads(source.read_bytes())["response"]["tool_calls"][0]["function"][
                "arguments"
            ]
            msgs.append(
                dict(
                    role="user",
                    content='返修你之前的提交，保持已有工作、服务、窗口关系。请解决上次错误：取药只有窗口没有患者门，咨询有患者门，J01不满足两个通行分支。外部医护不能借道J04药库进入后廊。本轮研究者指定将J01设为可穿行的候药区，through="J01"且distribution为空字符串。请重新提交完整修订图。'
                    + previous,
                )
            )
        if key == "G" and (folder.parent / "real3e" / "G-1.json").is_file():
            previous = json.loads((folder.parent / "real3e" / "G-1.json").read_bytes())["response"][
                "tool_calls"
            ][0]["function"]["arguments"]
            msgs.append(
                dict(
                    role="user",
                    content="返修你之前的提交。患者可进入你声明的医护通道，须纠正这处权限矛盾，保留机房工作门与候诊服务。更新协议中through是可穿行候诊房号串。"
                    + previous,
                )
            )
        for n in range(5):
            start = perf_counter()
            event = dict(model=m.name, maximum=m.max_output_tokens, attempt=n + 1)
            records.append(event)
            try:
                event["messages"] = list(msgs)
                msg = m.complete(msgs, [tool.definition()], lambda _: None)
                event["response"] = msg
                fn = msg["tool_calls"][0]["function"]
                if fn["name"] != tool.name:
                    raise ValueError(fn["name"])
                a = json.loads(fn["arguments"])
                validate(a, tool.parameters)
                d = tool.run(a)
                event["receipt"] = d
                if d["result"]["status"] != "verified":
                    history = d["result"].get("history")
                    raise ValueError(
                        str(history[-1]["check"]["errors"] if history else d["result"]["status"])
                    )
                break
            except (ValueError, KeyError, ModelError, ValidationError) as exc:
                if "distribution " in str(exc):
                    exc = ValueError(
                        str(exc) + " 将非分配候诊放在through字段，distribution必须为空字符串。"
                    )
                event["error"] = str(exc)
                if isinstance(exc, ModelError) and not exc.retryable:
                    break
                if event.get("response", {}).get("tool_calls"):
                    msgs.append({k: v for k, v in msg.items() if k != "usage"})
                    for call in msg["tool_calls"]:
                        msgs.append(
                            dict(
                                role="tool",
                                tool_call_id=call["id"],
                                content="失败，保留可行部分针对性纠正。model_infeasible 是现有共墙组合及房间尺寸无法满足，检查是否要求了不必要的成组工作门。"
                                + str(exc)[:400],
                            )
                        )
                else:
                    msgs.append(dict(role="user", content="请按要求调用工具"))
            finally:
                event["seconds"] = perf_counter() - start
                (folder / f"{key}-{n}.json").write_text(json.dumps(event, ensure_ascii=False), "utf8")
                print(
                    key,
                    n,
                    str(
                        event.get(
                            "error",
                            event.get("receipt", {}).get("result", {}).get("status", "no receipt"),
                        )
                    )[:160],
                    flush=True,
                )


if __name__ == "__main__":
    probe(ACCEPTANCE / sys.argv[1] / sys.argv[2])
