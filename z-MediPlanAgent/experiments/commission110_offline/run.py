"""Direct compiler diagnostics for rejected inputs. No role state or publications."""
import os
import sys
import tempfile
from pathlib import Path
import json
from copy import deepcopy

for flag in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[flag] = "false"


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("offline research")


sys.addaudithook(offline)
from core.tools import ToolError

from tools.commission_floor import compile_floor
from tools.group_brief import PROJECT, BRIEF
from tools.access_policy import DEFAULT_MODEL
from .index import inputs
from .probe import check_conditions, proposal
from tools.commission_contract import program, organize
from tools.traffic_design import consult

out = Path(tempfile.mkdtemp(prefix="commission110-check-"))
print(out, flush=True)


def save(name, value):
    (out / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")


file, project, c = inputs()
save("compiled", c)
assert os.getenv("MEDIPLAN_ACCESS_MODEL", DEFAULT_MODEL) == DEFAULT_MODEL

brief = program(dict(project_revision=1, contract_sha256=c["source_contract_sha256"],
                     decision="Unresolved conditions. No additional access.", flow_requirements=[]),
                lambda keys: {PROJECT: (1, project)})
access = consult({"brief_revision": 1}, read=lambda keys: {BRIEF: (1, brief)})
pool = access["candidates"]
conflicts = check_conditions(c, project)
save("conflicts", conflicts)
print(conflicts)
args = proposal(c, pool)
# Rotate only the validation order. No deletion of rejected openings.
for mode, kind in [("window","sterile_supply"), ("window","operating_room"), ("window","pharmacy"),
                   ("disposal","sterile_supply"), ("disposal","operating_room"), ("open","corridor")]:
    probe = deepcopy(args)
    probe["passages"].sort(key=lambda e: not (
        e["mode"] == mode and c["rooms"].get(e["b"], {}).get("kind") == kind))

    try:
        organize(probe, lambda keys: {BRIEF: (1, brief)})
    except ToolError as error:
        assert error.code == "circulation", error
    else:
        raise AssertionError("Unresolved access must be rejected")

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
assert len(conflicts) == 12 and len(c["journeys"]) == 15
assert access["input_sha256"] == brief["prediction"]["input_sha256"]
assert len(pool) == len(brief["prediction"]["candidates"]) == 40
