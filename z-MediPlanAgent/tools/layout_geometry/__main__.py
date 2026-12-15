"""Write the Layout geometry audit JSON and a self-contained plan SVG."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from core.store import Store
from core.tools import ToolError
from core.workspace import TEMP, prepare_workspace
from tools.layout_design import Snapshot
from tools.layout_quality import equipment_checks, measure

from .audit import audit_layout, current_layout
from .svg import render_svg


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="Project SQLite, opened read-only")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--candidate", type=Path, help="Structured floor_layout JSON file")
    source.add_argument("--revision", type=int, help="Current saved floor_layout revision")
    parser.add_argument("--criteria", type=Path, help="Optional JSON array of sourced numeric rules")
    parser.add_argument("--flow", action="append", default=[], help="Overlay one declared flow (repeatable)")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        prepare_workspace()
        with TemporaryDirectory(prefix="layout-audit-", dir=TEMP) as directory:
            database = Path(directory) / "snapshot.sqlite3"
            with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as original:
                with closing(sqlite3.connect(database)) as snapshot:
                    original.backup(snapshot)
            store = Store(database)
            criteria = read_json(args.criteria) if args.criteria else None
            if args.candidate:
                layout = read_json(args.candidate)
                report = audit_layout(store, layout, criteria=criteria)
            else:
                layout = current_layout(store, args.revision)
                report = audit_layout(store, revision=args.revision, criteria=criteria)
            assessment = None
            fixed = []
            if layout.get("delivery"):
                assessment = measure(Snapshot(store.read), layout)
                fixed = store.read(["project"])["project"][1].get("fixed_objects", [])
                if criteria is None:
                    report = assessment["audit"] | {"layout": report["layout"]}
            svg = render_svg(layout, report, flow_ids=args.flow, fixed=fixed,
                             witnesses=(assessment | {"equipment": equipment_checks(layout, assessment)})
                             if assessment else None, canvas_width=1360 if assessment else 980)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".layout-audit-", dir=args.output_dir) as staging:
            audit_path, svg_path = Path(staging) / "audit.json", Path(staging) / "plan.svg"
            audit_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                                  encoding="utf-8")
            svg_path.write_text(svg, encoding="utf-8")
            files = {"floor_layout.json": layout}
            if assessment:
                files["assessment.json"] = assessment
                files["equipment.json"] = {"layout": report["layout"], "scope": "equipment blocks only",
                                           "rooms": equipment_checks(layout, assessment)}
            for name, payload in files.items():
                (Path(staging) / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                                              allow_nan=False) + "\n", encoding="utf8")
            for path in Path(staging).iterdir():
                path.replace(args.output_dir / path.name)
    except ToolError as error:
        print(json.dumps({"error": error.code, "message": str(error), "object_ids": error.affected_entities},
                         ensure_ascii=True), file=sys.stderr)
        return 2
    except (OSError, ValueError, sqlite3.Error) as error:
        print(json.dumps({"error": "layout_audit_input_error", "message": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "issues": len(report["issues"]),
                      "output_dir": str(args.output_dir)}, ensure_ascii=True))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
