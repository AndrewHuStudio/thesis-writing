"""Load the versioned, dimensionless Layout12 training table. No raw plans are needed at runtime."""

import json
from hashlib import sha256

from core.workspace import ROOT

FILE = ROOT / "docs/layout12/priors.json"
SPLITS_SHA = "960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72"
REFERENCE_SHA = "fc853d10c8e85e181c0922788ac49303df92d84d1de2c1a102707a7d20f81fa7"


def load():
    payload = FILE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(payload).hexdigest() != REFERENCE_SHA:
        raise ValueError("Reference digest mismatch. Verify the frozen Layout12 training table.")
    data = json.loads(payload)
    if data["version"] != "12-A.1" or data["split_sha256"] != SPLITS_SHA or len(set(data["ids"])) != 88:
        raise ValueError("Layout12 needs the audited reference from the 88 training plans")
    return data
