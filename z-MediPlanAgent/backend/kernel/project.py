"""Project context, versioned artifacts, and the current design commission."""

import json
from copy import deepcopy

TARGETS = {
    "requirements": "需求分析草稿",
    "area": "房间表净面积核算",
    "topology": "空间拓扑关系",
    "plan": "含房间轮廓的几何平面",
    "review": "对应方案版本的审查记录",
    "other": "当前目录尚未定义的其他交付",
}
DEFAULT_INPUTS = {"brief": "", "rooms": [], "site": {}}
SCHEMA_VERSION = 1


def json_value(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def valid_targets(value):
    return (
        isinstance(value, list) and bool(value)
        and all(isinstance(item, str) and item in TARGETS for item in value)
        and len(value) == len(set(value))
    )


class Project:
    def __init__(self, snapshot=None):
        self.snapshot = snapshot if snapshot is not None else {
            "schema": SCHEMA_VERSION,
            "context": {name: [deepcopy(value)] for name, value in DEFAULT_INPUTS.items()},
            "artifacts": {},
            "tasks": [],
        }
        if not isinstance(self.snapshot, dict) or self.snapshot.get("schema") != SCHEMA_VERSION:
            raise ValueError("不支持此项目档案版本")

    @property
    def task(self):
        return self.snapshot["tasks"][-1]

    @property
    def context(self):
        return {name: values[-1] for name, values in self.snapshot["context"].items()}

    def prepare(self, goal, patch, targets, answer):
        tasks = self.snapshot["tasks"]
        if goal is None and not tasks:
            raise ValueError("新项目需要设计委托")
        if goal is not None and (not isinstance(goal, str) or not goal.strip()):
            raise ValueError("设计委托不能为空")
        if targets is not None and (goal is None or not valid_targets(targets)):
            raise ValueError("只在提交新委托时指定有效的交付类型")
        if answer is not None and (
            goal is not None or not isinstance(answer, str) or not answer.strip()
            or self.task["status"] != "needs_input"
        ):
            raise ValueError("请在同一委托等待答复时提供非空答复")
        if goal is not None and tasks and self.task["status"] == "running":
            raise ValueError("项目保留着中断的委托，请先续办")
        changed = self.update_context(patch)
        if goal is not None:
            tasks.append({
                "id": len(tasks) + 1, "goal": goal, "targets": list(targets or []), "answers": [],
                "history": [], "plan_steps": [], "status": "running", "message": "", "pending": None,
            })
            return True, True
        task = self.task
        if answer is not None:
            task["answers"].append({"question": task["pending"], "text": answer})
        if not changed and answer is None and task["status"] in {"completed", "needs_input"}:
            return False, False
        if task["status"] == "completed" and all(self.deliverable(target) for target in task["targets"]):
            return False, changed
        task.update(status="running", message="", pending=None)
        return True, True

    def update_context(self, patch):
        if not isinstance(patch, dict) or set(patch) - DEFAULT_INPUTS.keys():
            raise ValueError("项目资料只接受 brief、rooms 和 site 对象字段")
        changes = {}
        for name, value in patch.items():
            if not isinstance(value, type(DEFAULT_INPUTS[name])):
                raise ValueError(f"项目资料字段类型错误：{name}")
            versions = self.snapshot["context"][name]
            if json_value(value) != json_value(versions[-1]):
                changes[name] = deepcopy(value)
        for name, value in changes.items():
            self.snapshot["context"][name].append(value)
        return bool(changes)

    def input_versions(self, names):
        return {name: len(self.snapshot["context"][name]) for name in names}

    def current(self, kind):
        versions = self.snapshot["artifacts"].get(kind)
        if not versions:
            return None
        artifact = versions[-1]
        if artifact["task"] is not None:
            task_id, answer_count = artifact["task"]
            if len(self.snapshot["tasks"][task_id - 1]["answers"]) != answer_count:
                return None
        if artifact["inputs"] != self.input_versions(artifact["inputs"]):
            return None
        for source, version in artifact["reads"].items():
            items = self.snapshot["artifacts"].get(source)
            if not items or items[-1]["version"] != version or self.current(source) is None:
                return None
        return artifact

    def deliverable(self, kind):
        artifact = self.current(kind)
        return artifact is not None and (
            artifact["task"] is None or artifact["task"][0] == self.task["id"]
        )

    def artifacts(self):
        return {
            kind: artifact for kind in self.snapshot["artifacts"]
            if (artifact := self.current(kind)) is not None
        }

    def accept(self, capability, evidence, value):
        if not isinstance(value, dict) or not value:
            raise ValueError("能力未返回可验收的成果")
        json_value(value)
        versions = self.snapshot["artifacts"].setdefault(capability.target, [])
        artifact = {
            "version": len(versions) + 1, "producer": capability.producer, **evidence, "value": deepcopy(value),
        }
        versions.append(artifact)
        return artifact

    def incomplete(self, message):
        artifacts = self.artifacts()
        produced = any(
            "artifact" in step and step["artifact"] in artifacts
            and artifacts[step["artifact"]]["version"] == step["version"]
            for step in self.task["history"]
        )
        partial = any(self.deliverable(kind) for kind in self.task["targets"]) or produced
        self.task.update(status="partial" if partial else "blocked", message=message)

    def report(self):
        artifacts = self.artifacts()
        return deepcopy({
            **self.task,
            "delivered_targets": [kind for kind in self.task["targets"] if self.deliverable(kind)],
            "artifacts": {kind: artifact["value"] for kind, artifact in artifacts.items()},
            "artifact_versions": {
                kind: {key: value for key, value in artifact.items() if key != "value"}
                for kind, artifact in artifacts.items()
            },
            "context_versions": self.input_versions(DEFAULT_INPUTS),
            "stale_artifacts": [kind for kind in self.snapshot["artifacts"] if kind not in artifacts],
        })
