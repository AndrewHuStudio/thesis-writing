"""Local interface simulation. No agent turn, model transport or paid authorization."""
import os
import sys
import tempfile
from pathlib import Path
import json
from copy import deepcopy
from unittest.mock import patch

for flag in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[flag] = "false"


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("offline research")


sys.addaudithook(offline)
from agents.commission_design import runtime
from core.store import Store
from core.tools import ToolError
from mediplan import load_prompt

from tools.commission_floor import compile_floor
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY
from tools.access_policy import DEFAULT_MODEL
from .index import inputs
from .probe import check_conditions, proposal

out = Path(tempfile.mkdtemp(prefix="commission110-simulation-"))
print(out, flush=True)


def save(name, value):
    (out / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")


file, project, c = inputs()
save("compiled", c)
assert os.getenv("MEDIPLAN_ACCESS_MODEL", DEFAULT_MODEL) == DEFAULT_MODEL
store = Store(out / "simulated.sqlite3")
store.seed({PROJECT: project})
rt = runtime(None, store, load_prompt)
states = {}
events = []


def invoke(role, name, args, operation, **scope):
    state = states.setdefault(role, dict(agent=role, task_id="simulation-" + role,
        turn_id="offline", steps=0, completion_type="requirements" if role == "analyst" else role,
        completion_scope=dict(operation=operation, **scope), evidence=[]))
    registry = rt.registry(rt.agents[role], False)
    state["steps"] += 1
    key = name + str(state["steps"])
    call = dict(id=key, type="function", function=dict(name=name, arguments=json.dumps(args)))
    state["messages"] = [dict(role="assistant", tool_calls=[call])]
    with patch("core.runtime.get_stream_writer", return_value=events.append):
        result = rt.execute(state, rt.scoped_tools(state, registry))
    state["evidence"] = result.get("evidence", state["evidence"])
    receipt = json.loads(result["messages"][0]["content"])
    save(key, dict(simulated=True, args=args, receipt=receipt))
    print(key, str(receipt)[:350])
    return receipt


a = invoke("analyst", "program_ground_floor",
           dict(project_revision=1, expected_revision=0, contract_sha256=c["source_contract_sha256"],
                decision="离线模拟沿用既有五项推断，专项限制仍阻塞，不授权人员代替物品交接。", flow_requirements=[]),
           "program")
assert a["ok"]
rev, brief = store.read([BRIEF])[BRIEF]
save("brief", brief)
consult = invoke("topology", "consult_access", dict(brief_revision=rev), "organize", brief_revision=rev)
assert consult["ok"]
pool = consult["data"]["candidates"]
print(len(pool), list(pool.items())[:2])
print(c["planning_budget"], c["buildable_area"])



conflicts = check_conditions(c, project)
save("conflicts", conflicts)
print(conflicts)
args = proposal(c, pool)
assert rev == args["brief_revision"]
# Rotate only the validation order. No deletion of rejected openings.
for mode, kind in [("window","sterile_supply"), ("window","operating_room"), ("window","pharmacy"),
                   ("disposal","sterile_supply"), ("disposal","operating_room"), ("open","corridor")]:
    probe = deepcopy(args)
    probe["passages"].sort(key=lambda e: not (
        e["mode"] == mode and c["rooms"].get(e["b"], {}).get("kind") == kind))
    response = invoke("topology", "organize_ground_floor", probe, "organize", brief_revision=rev)
    assert not response["ok"] and response["error"]["code"] == "circulation"
assert store.read([ORG])[ORG][0] == 0

# Direct compiler diagnostics only. Never seed or attest the rejected graph.
graph = dict(nodes={n["id"]:n for n in args["nodes"]}, public_links=args["public_links"],
             passages=args["passages"], gates={k:dict(node=n,role=c["entrances"][k]["role"])
                                              for k,n in args["entrances"].items()})
layout = dict(pitch=7.5, traffic_sizes=[], decision="仅检查未发布草稿。柱距为临时结构试值。")
try:
    compile_floor(brief["problem"], graph, layout=layout)
except (ToolError, ValueError) as exc:
    save("direct_preflight", dict(unpublished=True, layout=layout, error=str(exc)))
    print("direct preflight", str(exc)[:400])
else:
    save("direct_preflight", dict(unpublished=True, layout=layout, blocked="missing accepted organization"))

# Explicit negative test of the formal geometry gate, requesting the next revision.
os.environ["MEDIPLAN_LAYOUT_SOLVER"] = "occupied-cells/1"
result = invoke("layout", "study_ground_floor", dict(**layout, organization_revision=1, expected_revision=0),
                "compose", organization_revision=1)
assert not result["ok"] and result["error"]["precondition"] == "schema:organization_revision:const"
revisions = {k:v[0] for k,v in store.read([PROJECT, BRIEF, ORG, STUDY]).items()}
print(revisions)
assert revisions == {PROJECT:1, BRIEF:1, ORG:0, STUDY:0}
save("revisions", revisions)
save("events", events)
assert len(conflicts) == 12 and len(c["journeys"]) == 15
assert consult["data"]["input_sha256"] == brief["prediction"]["input_sha256"]
assert len(pool) == len(brief["prediction"]["candidates"]) == 40
