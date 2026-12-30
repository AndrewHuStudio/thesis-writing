"""Shared readback helpers for the 11 audits and cards."""

import json, datetime
from core.workspace import ACCEPTANCE
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
from layout_engine.form_intent import public_network
from layout_engine.validation import fingerprint, measure
from layout_engine.floor_concept import failures
import networkx as nx

W = ACCEPTANCE / "11-1224"


def read(f):
    return json.loads(f.read_bytes())


def save(f, item):
    with f.open("x", encoding="utf8") as o:
        json.dump(item, o, ensure_ascii=False, allow_nan=False)


def log(s):
    print(s, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.datetime.now()) + " " + s + "\n")
