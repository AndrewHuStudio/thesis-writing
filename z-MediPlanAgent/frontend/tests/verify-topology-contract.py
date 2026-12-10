"""Validate the frontend mock against the checked-out backend without publishing it."""

import json
from pathlib import Path
import subprocess
import sys

frontend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(frontend.parent))

from jsonschema import Draft202012Validator
from tools.spatial_topology import (
    TOPOLOGY_SCHEMA, access_connectivity, check_network, check_nodes, index_entities, validate_instances,
)
from tools.topology_instance_plan import check_instance_plan

script = """
import { outpatientTopology } from './src/mocks/outpatient-topology.ts'
console.log(JSON.stringify(outpatientTopology.value))
"""
topology = json.loads(subprocess.check_output(
    ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
    cwd=frontend, encoding="utf-8",
))
Draft202012Validator(TOPOLOGY_SCHEMA).validate(topology)
index = index_entities(topology)
rooms = {node["room_id"]: {"count": {"value": node["quantity"]}} for node in topology["nodes"]}
check_nodes(index["nodes"], index["groups"], rooms)
check_network(index)
validate_instances(topology)
assert access_connectivity(topology["nodes"], topology["relations"]) == topology["connectivity"]
connectivity, readiness = check_instance_plan(topology, lambda *_: ())
assert connectivity == topology["instance_connectivity"]
assert readiness == topology["geometry_readiness"]
print(f"Backend v{topology['schema_version']} contract verified for {len(topology['instances'])} space instances")
