"""Run from V2 with python -B -m tools.drawing RECEIPT_ID."""
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import fromstring

from app.cli import ROOT
from app.results import read_selection
from core.data import Denied, encode, require
from .checks import review
from .sheet import render


def _sheet(token, record):
    receipt = review(record)
    versions = record["versions"]
    source = [
        f'任务  {record["job_id"]}',
        f'项目 v{versions["project"]}    房表 v{versions["brief"]}    拓扑 v{versions["topology"]}'
        f'    布局 v{versions["layout"]}    选案 v{versions["selection"]}    槽位 {record["slot"]}（从 0 起）',
        f"凭证  {token}",
    ]
    return render(record["brief"], record["candidate"]["geometry"], receipt, source)


def _save(root, token, content):
    """Stage, read back and link once. A previous, different drawing is never replaced."""
    require(re.fullmatch("[0-9a-f]{64}", token), "invalid_receipt")
    folder = root / "drawings"
    path = folder / (token + ".svg")
    require(root.is_dir() and folder.resolve() == folder, "unsafe_destination")
    folder.mkdir(exist_ok=True)
    require(folder.resolve(strict=True) == folder and not (root / "STOP").exists(), "stopped")
    fromstring(content)
    with TemporaryDirectory(dir=folder, prefix=".drawing-") as temp:
        stage = Path(temp) / "sheet.tmp"
        with stage.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        require(stage.resolve() == stage and stage.read_bytes() == content, "readback_failed")
        require(not (root / "STOP").exists(), "stopped")
        try:
            os.link(stage, path)
        except FileExistsError:
            require(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1
                    and path.read_bytes() == content, "output_conflict")
    return path


def draw(receipt_id):
    require(type(receipt_id) is str and re.fullmatch("[0-9a-f]{64}", receipt_id), "invalid_receipt")
    workspace = ROOT / "workspace"
    require(not (workspace / "STOP").exists(), "stopped")
    record = read_selection(receipt_id)
    content = _sheet(receipt_id, record)
    require(encode(record) == encode(read_selection(receipt_id)), "selection_changed")
    path = _save(workspace, receipt_id, content)
    selection = record["selection"]
    return dict(status=selection["status"], completed=False, pending=selection["pending"],
                receipt_id=receipt_id, slot=record["slot"], candidate_id=selection["candidate_id"],
                path=path.relative_to(ROOT).as_posix())


def main():
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("python -B -m tools.drawing RECEIPT_ID")
        return 0
    try:
        require(len(sys.argv) == 2, "receipt_id_required")
        report = draw(sys.argv[1])
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Denied) else "drawing_failed"
        print(json.dumps(dict(status="refused", reason=reason)), file=sys.stderr)
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
