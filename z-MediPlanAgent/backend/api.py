"""Protocol v1. This process has no Rhino or UI dependency."""
import json
import sys

request = json.load(sys.stdin)
if request != {"protocol": 1, "operation": "health"}:
    raise ValueError("Unsupported request")
print(json.dumps({"protocol": 1, "status": "ready"}))
