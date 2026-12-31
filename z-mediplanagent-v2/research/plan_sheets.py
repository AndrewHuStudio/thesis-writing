"""Read-only A3 comparison of a published topology with a candidate or an isolated trial."""
import argparse
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.drawing.architectural import render_plan
from services.drawing.topology import render_topology
from services.geometry.inputs import read, require
from services.geometry.verification import replay
from research.trial_geometry import trial_geometry


def sheets(state, *, trial=None, scale=100, title=""):
    """Return SVG bytes only. No trial produces a receipt, candidate or review."""
    data = {k: state[k] for k in ("site", "brief", "topology")}
    version = state["versions"]["topology"]
    stamp = f"第 {state['turn']} 轮  /  拓扑第 {version} 版"
    if trial is None:
        candidate = state.get("candidate")
        require(candidate, "missing_candidate")
        replay(**data, candidate=candidate)
        geometry = candidate["geometry"]
        stage, label = "研究候选，待专业复核", "首层平面图"
    else:
        problem = read(**data)
        geometry, gaps = trial_geometry(problem, trial)
        n = len(geometry["rooms"])
        count = len(problem.rooms)
        label = "首层试排图" if n == count else "局部试排图"
        stage = f"离线诊断  {n}/{count} 间"
        if gaps:
            stage += "  未落实 " + "、".join(gaps[:3]) + (f" 等 {len(gaps)} 处" if len(gaps) > 3 else "")
        stage += "  未验收"
    heading = title + "  " if title else ""
    note = stamp + "    " + stage
    topology = render_topology(data["brief"], data["topology"], geometry=geometry,
                               caption=heading + "首层空间拓扑图", note=note)
    plan = render_plan(data["brief"], geometry, caption=heading + label, note=note, scale=scale)
    return topology, plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trial", type=Path)
    parser.add_argument("--scale", type=int, default=100)
    parser.add_argument("--title", default="")
    args = parser.parse_args()
    state = json.loads(args.result.read_bytes())
    trial = json.loads(args.trial.read_bytes()) if args.trial else None
    drawings = sheets(state, trial=trial, scale=args.scale, title=args.title)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in zip(("topology.svg", "plan.svg"), drawings):
        (args.output / name).write_bytes(data)


if __name__ == "__main__":
    main()
