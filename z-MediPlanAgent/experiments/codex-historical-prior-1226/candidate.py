"""Build a disposable candidate from the recorded checkout. Never modify the checkout."""
import difflib
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
Z = HERE.parents[1]
ENTRY = "agents/commission_design.py"
PROMPTS = {
    "prompts/group/commission_topology.md": """
当 consult_history 可用时，可围绕本案的疑点查阅历史证据。对照委托和当版服务组，比较组团的拆合与共享、候诊范围、不同入口与厅廊的连接，以及医患、洁污流线。可比较多种组织或提出案例未覆盖的构思。原观察区、推断组团和模型候选分开解释。历史直连没有本案授权含义。
通过 history_review 引用本轮查询的 H 编号和具体指标，指明相关组、房间或入口 ID，说明选择、拒绝或暂缓的依据与方案。实际意图仍须由本版组织参数表达。核对 Layout 返回的受影响对象、证据与编译阻碍，避免重复不可行的条件。
""",
    "prompts/group/commission_layout.md": """
当 consult_history 可用时，可结合可建域、入口限制与当版组织意图，查询需要的组团、候诊、交通、相对面积或形状分布。比较房形、组团边界及整体轮廓的不同可能。标注覆盖不代表建筑边界，比例不能推成历史米制。禁止以频率选择唯一构形或替代硬条件。
用 history_review 记录本轮 H 编号、指标、具体受影响对象和选拒理由。proposal 写给 Topology，说明需保留或调整的联系、理由与待核事项。只将返回的真实坐标和复核结果视为实现证据。
""",
}
INPUTS = ["mediplan.py", ENTRY, "prompts/group/protocol.md",
          "prompts/group/commission_lead.md", "prompts/group/commission_analyst.md", *PROMPTS]
DEPENDENCIES = ["tools/commission_contract.py", "tools/commission_floor.py", "tools/traffic_design.py",
                "agents/layer_design.py", "agents/group_design.py", "agents/scale_design.py",
                "tools/medigraph.py", "tools/clinical_routes.py", "tools/group_brief.py", "core/runtime.py"]


def modify(name, src):
    if name in PROMPTS:
        return src.rstrip() + "\n" + PROMPTS[name]
    if name != ENTRY:
        return src
    # Supply this option only to the isolated commissioning branch. Preserve all other roles and limits.
    changes = [
        ("def status(store,state):", "def status(store,state, *, history=None):"),
        ("    return dict(contract=summary,brief_revision=rev,organization_revision=o,study_revision=s,",
         "    if history:\n        from history_binding import evidence_context\n"
         "        evidence_context(summary, role, store, history)\n"
         "    return dict(contract=summary,brief_revision=rev,organization_revision=o,study_revision=s,"),
        ("def runtime(model,store,load_prompt,**limits):",
         "def runtime(model,store,load_prompt,*,history=None,**limits):"),
        ("    active=[replace(a,tools=", "    extra = ()\n    runtime_type = Runtime\n"
         "    if history:\n        from history_binding import register_history, CommissionHistory\n"
         "        extra = register_history(grants, history)\n"
         "        if extra:\n            runtime_type = partial(CommissionHistory, history=history)\n"
         "    active=[replace(a,tools="),
        ("return Runtime(model,store,active,(analyst,consult,topology,layout),",
         "return runtime_type(model,store,active,(analyst,consult,topology,layout,*extra),"),
        ("task_context=partial(status,store)", "task_context=partial(status,store,history=history)"),
    ]
    for old, new in changes:
        if src.count(old) != 1:
            raise ValueError("Candidate anchor changed: " + old)
        src = src.replace(old, new)
    return src


def verify():
    baseline = json.loads((HERE / "baseline.json").read_bytes())
    for name in INPUTS + DEPENDENCIES:
        if sha256((Z / name).read_bytes()).hexdigest() != baseline["z-MediPlanAgent/" + name]:
            raise ValueError(f"Concurrent edit in {name}; do not apply the candidate")
    return baseline


def prepare(directory):
    if "mediplan" in sys.modules or "agents.commission_design" in sys.modules:
        raise RuntimeError("Use a fresh process to verify import origins")
    baseline = verify()
    patch, hashes = [], {}
    for name in INPUTS:
        path = Z / name
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != baseline["z-MediPlanAgent/" + name]:
            raise ValueError("Registration changed during staging")
        source = raw.decode("utf-8").replace("\r\n", "\n")
        revised = modify(name, source)
        dest = directory / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open("xb") as f:
            f.write(raw if revised == source else revised.encode())
        hashes[name] = dict(before=sha256(raw).hexdigest(), staged=sha256(dest.read_bytes()).hexdigest())
        if source != revised:
            patch.extend(difflib.unified_diff(source.splitlines(True), revised.splitlines(True),
                                              "a/z-MediPlanAgent/" + name, "b/z-MediPlanAgent/" + name))
    diff = "".join(patch)
    sys.path.insert(0, str(directory))
    return diff, hashes


if __name__ == "__main__":
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=HERE) as temp:
        diff, hashes = prepare(Path(temp))
        (HERE / "registration.patch").write_text(diff, encoding="utf8", newline="\n")
        (HERE / "candidate_hashes.json").write_text(json.dumps(hashes, indent=2), encoding="utf8")
