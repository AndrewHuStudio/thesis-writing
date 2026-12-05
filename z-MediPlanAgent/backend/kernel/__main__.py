"""Run a design commission locally. The model receives only the supplied case."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .execution import run
from .model import Model, ModelError
from .project import TARGETS, Project
from .store import ProjectConflict, ProjectStore


def main(argv=None):
    parser = argparse.ArgumentParser(description="MediPlan V2 设计智能体")
    parser.add_argument("goal", nargs="?", help="新设计委托，省略则在指定项目中续办当前委托")
    parser.add_argument("--context", type=Path, help="UTF-8 JSON 资料，可更新 brief、rooms 或 site")
    parser.add_argument("--project", type=Path, help="本机 SQLite 项目档案")
    parser.add_argument("--answer", help="对项目当前提问的答复")
    parser.add_argument("--target", choices=TARGETS, action="append", help="明确指定交付类型，可重复")
    parser.add_argument("--max-steps", type=int, default=8, help="本次运行最多执行多少次 Lead 决策")
    parser.add_argument("--inspect", action="store_true", help="离线查看已保存的项目和成果版本")
    args = parser.parse_args(argv)
    store = ProjectStore(args.project) if args.project else None
    try:
        if args.inspect:
            if store is None or any((args.goal, args.context, args.answer, args.target)):
                raise ValueError("--inspect 需要 --project，仅读取项目")
            revision, snapshot = store.load()
            if snapshot is None:
                raise ValueError("没有已保存的项目")
            result = Project(snapshot).report() | {"project_revision": revision, "archive": snapshot}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.goal is None and store is None:
            raise ValueError("请提供委托，或指定已有项目继续")
        context = json.loads(args.context.read_text(encoding="utf-8-sig")) if args.context else {}
        if not isinstance(context, dict):
            raise ValueError("项目资料须为 JSON 对象")
        model = Model()
        result = run(model, goal=args.goal, context=context, targets=args.target, answer=args.answer,
                     store=store, max_steps=args.max_steps)
        result["model"] = model.name
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "completed" else 2
    except (ValueError, OSError, ModelError, ProjectConflict, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("运行已中断，可从项目最近保存的步骤续办。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
