"""Readback helpers for the 11B audits and cards."""

import datetime
from .bridge11 import (
    read,
    save,
    PROJECT,
    BRIEF,
    ORG,
    STUDY,
    FLOOR,
    measure,
    failures,
    public_network,
    nx,
)
from core.workspace import ACCEPTANCE

W = ACCEPTANCE / "11B-1224"


def log(s):
    print(s, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.datetime.now()) + " " + s + "\n")
