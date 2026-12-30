"""Configuration and readback helpers for the 12 audits and cards."""

from datetime import datetime
import os, sys


def configure():
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
    )

from core.workspace import ACCEPTANCE
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR, ALL
from .bridge11 import read, save

W = ACCEPTANCE / "12-1224"


def log(s):
    print(s, file=sys.__stdout__, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.now()) + " " + s + "\n")
