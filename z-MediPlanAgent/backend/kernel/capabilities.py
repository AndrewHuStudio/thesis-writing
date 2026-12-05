"""The composition point for supported Lead actions."""

from dataclasses import dataclass
from functools import partial
from typing import Callable

from .agents import requirements
from .tools import area_schedule


@dataclass(frozen=True)
class Capability:
    target: str
    producer: str
    description: str
    execute: Callable[[dict], dict]
    inputs: tuple[str, ...]
    required_inputs: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    required_artifacts: tuple[str, ...] = ()
    task_bound: bool = False


def capabilities(model):
    return {
        "requirements": Capability(
            "requirements", "requirements_agent", "委派需求分析，生成含原文依据的需求草稿",
            partial(requirements, model=model), ("brief", "rooms", "site"),
            reads=("area",), task_bound=True,
        ),
        "area": Capability(
            "area", "room_area_tool", "用结构化房间表计算净面积，可复用同版本清单的计算结果",
            area_schedule, ("rooms",), required_inputs=("rooms",),
        ),
    }
