"""Read the selected boundary and stream a public handoff before a tool can run."""

from functools import partial
from itertools import pairwise
from math import dist

from integrations.chat_stream import publish_text, stream_chat
from domain.inputs import DesignError, boundary_from
from tools.design_prompts import BOUNDARY_HANDOFF


def read_handoff(chunks, publish, expected):
    header = ""
    chunks = iter(chunks)
    for chunk in chunks:
        first, separator, rest = chunk.partition("\n")
        header += first
        if len(header) > 32:
            break
        if separator and header.strip() == expected:
            reply = publish_text(rest.lstrip(), chunks, publish, trim_end=True)
            return dict(reply, action=expected)
        if separator:
            break
    raise DesignError("这次边界分析没有给出与项目资料相符的下一步。请重新发起分析。")


def plan_boundary(config, source, publish):
    boundary = boundary_from(source)
    message = source.get("message")
    count = source.get("space_count")
    missing = source.get("missing_dimensions")
    if (not isinstance(message, str) or not message.strip() or len(message) > 2000 or
            type(count) is not int or count < 0 or not isinstance(missing, list) or
            any(item not in ("房间清单", "房间面积", "门宽", "走廊净宽") for item in missing)):
        raise DesignError("缺少可供主助手核对的设计请求或空间清单摘要。")
    has_program = source.get("has_program") is True
    redraft = source.get("redraft") is True
    expected = "propose" if redraft or not has_program else "review" if missing else "generate"
    lengths = [round(dist(a, b), 2) for a, b in pairwise(boundary["local_ring"])]
    facts = dict(boundary=dict(boundary["summary"], edge_lengths_m=lengths,
                               entrance_selected=not boundary["entrance_suggested"]),
                 has_brief=source.get("has_brief") is True, has_program=has_program, space_count=count,
                 missing_dimensions=missing, redraft=redraft, message=message)
    return stream_chat(config, BOUNDARY_HANDOFF, facts, publish, reader=partial(read_handoff, expected=expected))
