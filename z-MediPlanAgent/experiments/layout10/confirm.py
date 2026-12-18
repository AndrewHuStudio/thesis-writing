"""Frozen, independent commissions with explicit role and team budgets."""

import sys
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex

from . import OUT
from .bench import freeze, get, write
from .live import execute
from .test_agent import live

IDS = ("L0A", "L2B", "L4A", "L4C")


def run():
    base = OUT / "blind"
    locked = get(base / "lock.json")
    if freeze() != locked["files"]:
        raise RuntimeError("Source changed after freeze")
    dest = OUT / "confirm"
    if not dest.exists():
        dest.mkdir()
        seed = token_hex(20)
        cases = [r for r in live(seed) if r["id"] in IDS]
        write(
            dest / "inputs.json",
            {"seed": seed, "source": locked["source"], "cases": cases, "role_limit": 26, "task_limit": 70},
        )
    cases = get(dest / "inputs.json")["cases"]

    def design(c):
        initial = dest / c["id"]
        extend = "resume" in sys.argv
        folder = dest / ("resume" + c["id"]) if extend else initial
        if folder.exists():
            return get(folder / "result.json")["status"]
        if extend and get(initial / "result.json")["stop_reason"] != "task_budget":
            return "no extension"
        receipt = execute(
            folder, c, role_limit=26, task_limit=70, initial=initial if extend else None, resume=extend
        )
        return receipt["status"]

    with ThreadPoolExecutor(4) as pool:
        print(list(pool.map(design, cases)))
    if freeze() != locked["files"]:
        raise RuntimeError("Source drift during confirmation")


if __name__ == "__main__":
    run()
