"""Apply one Lead action per observation and save each verified checkpoint."""

from copy import deepcopy

from .capabilities import capabilities
from .lead import decide
from .model import ModelError
from .project import TARGETS, Project


def missing_for(project, capability):
    context = project.context
    return (
        [key for key in capability.required_inputs if not context[key]],
        [key for key in capability.required_artifacts if project.current(key) is None],
    )


def lead_context(project, actions):
    task = project.task
    artifacts = project.artifacts()
    registered = {}
    for key, capability in actions.items():
        missing_inputs, missing_artifacts = missing_for(project, capability)
        registered[key] = {
            "description": capability.description, "produces": capability.target,
            "missing_inputs": missing_inputs, "missing_artifacts": missing_artifacts,
        }
    earlier_decisions = [
        {"task": previous["id"], **answer}
        for previous in project.snapshot["tasks"][:-1]
        for answer in previous["answers"]
    ]
    return deepcopy({
        "goal": task["goal"], "targets": task["targets"], "answers": task["answers"],
        "earlier_decisions": earlier_decisions[-6:],
        "context": project.context, "context_versions": project.input_versions(project.context),
        "plan_steps": task["plan_steps"], "registered_actions": registered, "target_types": TARGETS,
        "artifacts": artifacts, "recent_receipts": task["history"][-6:],
        "delivered_targets": [kind for kind in task["targets"] if project.deliverable(kind)],
    })


def ask(project, reply, event, actions):
    reason, field = reply.get("reason"), reply.get("field")
    if reason not in ("missing_input", "design_choice", "authorization"):
        raise ValueError("提问需要标明缺项、重大设计取舍或授权")
    if reason == "missing_input":
        context = project.context
        if not isinstance(field, str) or field not in context:
            raise ValueError("请指出具体缺少的项目字段")
        if context[field] and not any(
            item.get("status") == "rejected"
            and item.get("action") in actions
            and field in actions[item["action"]].required_inputs
            and item.get("inputs", {}).get(field) == project.input_versions([field])[field]
            for item in project.task["history"]
        ):
            raise ValueError("该项目字段已有资料，请先使用或校验")
    pending = {"reason": reason, "question": event["message"]}
    if reason == "missing_input":
        pending["field"] = field
    project.task.update(status="needs_input", pending=pending, message=event["message"])
    event.update(status="awaiting_user", pending=pending)


def invoke(project, capability, event):
    inputs = project.input_versions(capability.inputs)
    event["inputs"] = inputs
    missing_inputs, missing_artifacts = missing_for(project, capability)
    if missing_inputs or missing_artifacts:
        raise ValueError("缺少能力输入 " + ", ".join(missing_inputs + missing_artifacts))
    existing = project.current(capability.target)
    if existing and not capability.task_bound:
        event.update(status="reused", artifact=capability.target, version=existing["version"])
        return
    reads = {
        key: artifact for key in dict.fromkeys(capability.reads + capability.required_artifacts)
        if (artifact := project.current(key)) is not None
    }
    packet = {
        "assignment": event["assignment"],
        "context": {key: project.context[key] for key in capability.inputs},
        "artifacts": reads,
    }
    task = project.task
    evidence = {"inputs": inputs, "reads": {key: item["version"] for key, item in reads.items()}, "task": None}
    event["reads"] = evidence["reads"]
    if capability.task_bound:
        packet.update(goal=task["goal"], answers=task["answers"])
        evidence["task"] = [task["id"], len(task["answers"])]
    value = capability.execute(deepcopy(packet))
    artifact = project.accept(capability, evidence, value)
    event.update(status="accepted", artifact=capability.target, version=artifact["version"])


def advance(project, model, actions):
    task = project.task
    event = {}
    if isinstance(name := getattr(model, "name", None), str):
        event["model"] = name
    try:
        decision = decide(model, lead_context(project, actions))
    except ModelError as error:
        project.incomplete(str(error))
        event.update(status="failed", error=str(error))
    except ValueError as error:
        event.update(status="rejected", error=str(error))
    else:
        try:
            targets, plan, action, message, assignment, reply = decision
            event.update(action=action, plan_steps=plan, message=message, assignment=assignment)
            if task["targets"] and set(targets) != set(task["targets"]):
                raise ValueError("交付目标已经锁定")
            if not task["targets"]:
                task["targets"] = targets
            task["plan_steps"] = plan
            if action in actions:
                invoke(project, actions[action], event)
            elif action == "finish":
                missing = [key for key in task["targets"] if not project.deliverable(key)]
                if missing:
                    raise ValueError("缺少当前版本的实际成果 " + ", ".join(missing))
                task.update(status="completed", message=message)
                event["status"] = "completed"
            elif action == "ask":
                ask(project, reply, event, actions)
            elif action == "stop":
                project.incomplete(message)
                event["status"] = task["status"]
            else:
                raise ValueError("动作未获授权，当前没有该已注册能力")
        except ValueError as error:
            event.update(status="rejected", error=str(error))
        except ModelError as error:
            event.update(status="failed", error=str(error))
    task["history"].append(event)


def run(model, *, goal=None, context=None, targets=None, answer=None, store=None, max_steps=8):
    if type(max_steps) is not int or not 1 <= max_steps <= 30:
        raise ValueError("决策次数应为 1 到 30 的整数")
    revision, snapshot = store.load() if store is not None else (0, None)
    project = Project(snapshot)
    ready, changed = project.prepare(goal, {} if context is None else context, targets, answer)

    def checkpoint():
        nonlocal revision
        if store is not None:
            revision = store.save(revision, project.snapshot)

    if changed:
        checkpoint()
    if ready:
        actions = capabilities(model)
        for step in range(max_steps):
            advance(project, model, actions)
            if project.task["status"] == "running" and step == max_steps - 1:
                project.incomplete("达到本次运行的决策次数上限，可继续当前委托")
            checkpoint()
            if project.task["status"] != "running":
                break
    return project.report() | {"project_revision": revision if store is not None else None}
