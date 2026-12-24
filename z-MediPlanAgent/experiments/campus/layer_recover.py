"""Single allowed recovery from the failed Layout transaction. No new user turn or budget."""

import sys, os, subprocess
from datetime import datetime
from hashlib import sha256
from agents.scale_design import target
from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from tools.group_brief import ALL
from .layer_run import BATCH, ROOT, MODE, load, log, write, local_env


def recover(label):
    local_env()
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = MODE
    folder = BATCH / label
    src = folder / "project.sqlite3"
    first = folder / "cold"
    result = load(first / "end.json")
    start = load(first / "start.json")
    bug = load(folder / ("rotation-error.json" if label == "small" else "names-replay.json"))
    assert not src.with_name(src.name + "-wal").exists()
    assert bug["digest"] == sha256(src.read_bytes()).hexdigest()
    if label == "small":
        fixed = load(folder / "rotation-replay.json")
        assert (
            bug["digest"] == fixed["digest"]
            and bug["call_id"] == fixed["call"]
            and fixed["params"] == bug["params"]
        )
        assert (
            result["exit"] == 1
            and result["versions"]["ground_study"] == 0
            and result["versions"]["ground_organization"] == 1
        )
        assert b"IndexError: list index out of range" in (first / "events.jsonl").read_bytes()
    elif label == "medium":
        assert bug["before"] == "root" and bug["after"] == "prior" and bug["no_write"]
        assert (
            not result["versions"]["ground_organization"]
            and not result["versions"]["ground_study"]
            and result["exit"] != 0
        )
    else:
        raise ValueError(label)
    model = ApiyiModel.from_agent_config(settings())
    assert target(model) == start["host"] and model.name == start["model"]
    dest = folder / "repair"
    dest.mkdir()
    copy = dest / "project.sqlite3"
    with copy.open("xb") as fp:
        fp.write(src.read_bytes())
    args = ["mediplan.py", "--db", str(copy), "--events", "resume", bug["tid"]]
    write(
        dest / "start.json",
        start | dict(time=str(datetime.now()), args=args, source=bug["digest"], resume_call=bug["call_id"]),
    )
    log(label + " 恢复原中断事务，不追加提示、步骤或人为设计。")
    with (dest / "events.jsonl").open("xb") as err, (dest / "result.json").open("xb") as out:
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", *args],
            cwd=ROOT,
            env=os.environ | dict(MEDIPLAN_SCALE_RUN="authorized"),
            stdout=out,
            stderr=err,
        )
    out = load(dest / "result.json") if (dest / "result.json").stat().st_size else {}
    end = dict(
        time=str(datetime.now()),
        exit=proc.returncode,
        status=out.get("status"),
        steps=out.get("budget"),
        delivery=out.get("delivery"),
        versions={k: v[0] for k, v in Store(copy).read(ALL).items()},
    )
    with (dest / "handoff.json").open("xb") as out, (dest / "handoff-errors.log").open("xb") as err:
        end["handoff"] = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "mediplan.py", "--db", str(copy), "handoff"],
            cwd=ROOT,
            stdout=out,
            stderr=err,
        ).returncode
    write(dest / "end.json", end)
    log(label + " 补测停止 " + str(end))
    print(end)


if __name__ == "__main__":
    assert sys.argv[1] == "live"
    recover(sys.argv[2])
