"""Independent readback via unmodified mediplan.py in a new process. Never start or resume."""

import json, subprocess, sys
from .delivery12 import W, configure, log, read, save
from .audit12 import audit, history, lines


def run(label):
    configure()
    folder = W / label
    task = read(folder / "inspect.json")["task_id"]
    before = history(folder)
    proof = {}
    for action in ("inspect", "handoff"):
        cmd = [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "mediplan.py",
            "--db",
            str(folder / "project.sqlite3"),
            "--env-file",
            str(W / "local.env"),
            action,
        ]
        if action == "inspect":
            cmd.append(task)
        raw = subprocess.run(cmd, capture_output=True, check=True)
        data = json.loads(raw.stdout)
        original = read(folder / (action + ".json"))
        assert data == original
        proof[action] = len(raw.stdout)
    assert history(folder) == before
    print(label, proof)
    return proof


if __name__ == "__main__":
    for label in sys.argv[1:]:
        proof = run(label)
        checked = audit(label)
        assert json.loads(json.dumps(checked)) == read(W / label / "verified.json")
        log(
            f"{label} 独立进程重开未注入模型的 mediplan.py inspect、handoff。完整 JSON 与原调用逐项一致，版本表不变。"
        )
