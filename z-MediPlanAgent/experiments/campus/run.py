"""Current experimental entry. The sizing runs and subsequent floors never share a Store."""

import json
import os
import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT, BRIEF
from .schedule import request

DATA = ACCEPTANCE / "sites-1222"
INPUT = Path(__file__).parent / "inputs"


def frozen(size):
    obj = json.loads((INPUT / (size + ".json")).read_bytes())
    if obj["sha256"] != fingerprint(obj["project"]):
        raise ValueError("input digest changed")
    return obj["project"]


def checked_dwell(original, review):
    """A duration-only review cannot replace quantities, assumptions on demand or trip IDs."""
    from math import ceil

    old, new = original["brief"], review["brief"]
    if any(old[k] != new[k] for k in ("peak_hour", "escorts", "per_person")):
        raise ValueError("arrival assumptions drift")
    occupants = ceil(old["peak_hour"] * (1 + old["escorts"]) * new["dwell_minutes"] / 60)
    return original | {
        "brief": old
        | dict(
            dwell_minutes=new["dwell_minutes"],
            occupants=occupants,
            lobby=ceil(occupants * old["per_person"]),
            decision="保留首版功能、房间、床座及高峰到达，仅采用复核的入口停留时间，剔除各科独立候诊、候检和窗口排队。",
        )
    }


def freeze(batch, size):
    path = DATA / batch
    store = Store(path / (size + ".sqlite3"))
    b = store.read([BRIEF])[BRIEF][1]
    if not b or json.loads((path / (size + ".result")).read_bytes())["status"] != "completed":
        raise ValueError("incomplete sizing")
    p = b["problem"]
    INPUT.mkdir(exist_ok=True)
    review = path / (size + ".review-result")
    if review.exists():
        if json.loads(review.read_bytes())["status"] != "completed":
            raise ValueError("incomplete review")
        p = checked_dwell(store.read_revision(BRIEF, 1)[0]["problem"], p)
    with (INPUT / (size + ".json")).open("x", encoding="utf8") as f:
        json.dump(dict(project=p, sha256=fingerprint(p)), f, ensure_ascii=False, indent=2)


def extend(folder, size, steps):
    """Resume the same interrupted task and keep the original events and result intact."""
    run_info = json.loads((folder / (size + ".run")).read_bytes())
    before = json.loads((folder / (size + ".result")).read_bytes())
    if before["status"] != "limit_reached" or int(steps) <= 0:
        raise ValueError("Only exhausted tasks can receive additional steps")
    db = folder / (size + ".sqlite3")
    if not db.is_file():
        raise FileNotFoundError(db)
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(db),
        "--events",
        "resume",
        before["task_id"],
        "--extend-steps",
        str(int(steps)),
    ]
    with (
        (folder / (size + ".resume.events")).open("xb") as log,
        (folder / (size + ".resume.result")).open("xb") as out,
    ):
        (folder / (size + ".resume.run")).write_text(json.dumps(cmd[7:]), "utf8")
        subprocess.run(
            cmd,
            cwd=ROOT,
            env=os.environ
            | dict(
                MEDIPLAN_BUILDING_EXPERIMENT=run_info.get("mode", "weave"),
                MEDIPLAN_ACCESS_MODEL=run_info.get("model", "Frequency"),
            ),
            stdout=out,
            stderr=log,
            check=True,
        )


def run(mode, batch, size, emphasis=""):
    if mode == "extend-cluster":
        return extend(ACCEPTANCE / "sites-1223" / batch, size, emphasis)
    if mode == "extend":
        return extend(DATA / batch, size, emphasis)
    if mode == "freeze":
        return freeze(batch, size)
    folder = (ACCEPTANCE / "sites-1223" if mode == "cluster" else DATA) / batch
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (size + ".sqlite3")
    if path.exists():
        raise FileExistsError(path)
    if mode == "size":
        p = request(size)
        goal = "结合临床服务要求和真实案例证据，独立编制首层面积、房间、容量与共享策划，发布任务书。"
        options = [
            "--task-type",
            "requirements",
            "--task-scope",
            '{"operation":"program"}',
            "--task-steps",
            "14",
        ]
    elif mode in ("weave", "cluster"):
        p = frozen(size)
        goal = "从冻结任务空白起案，独立构思并发布可复验首层，说明实测取舍。" + emphasis
        options = ["--task-steps", "68"]
    elif mode == "design":
        p = frozen(size)
        goal = "为全新不规则用地委托设计首层。完整保留冻结任务，结合来向设计接入与组团，按实测反馈权衡，发布一份可复验成果，说明代价。"
        options = ["--task-steps", "54"]
    else:
        raise ValueError(mode)
    Store(path).seed({PROJECT: p})
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(path),
        "--events",
        "start",
        goal,
        *options,
    ]
    (folder / (size + ".run")).write_text(
        json.dumps(
            dict(
                input=fingerprint(p),
                goal=goal,
                options=options,
                mode=mode,
                model=os.getenv("MEDIPLAN_ACCESS_MODEL", "Frequency"),
            ),
            ensure_ascii=False,
        ),
        "utf8",
    )
    with (folder / (size + ".events")).open("xb") as log, (folder / (size + ".result")).open("xb") as out:
        env = os.environ.copy()
        env["MEDIPLAN_BUILDING_EXPERIMENT"] = mode
        r = subprocess.run(cmd, cwd=ROOT, stdout=out, stderr=log, check=False, env=env)
    print(size, r.returncode, flush=True)
    r.check_returncode()


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                lambda s: run(sys.argv[1], sys.argv[2], s, *sys.argv[4:]),
                sys.argv[3] if len(sys.argv) > 3 else "LMS",
            )
        )
