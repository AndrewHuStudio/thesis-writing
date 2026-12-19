"""Replay cited trials without changing the acceptance records or the reference drawings."""

import sys
from tempfile import TemporaryDirectory
from pathlib import Path

from core.workspace import TEMP
from tools.layout17.agents import reassess
from tools.layout_geometry.audit import fingerprint

from .batch import BASE, execute, read, write
from .holdout import manifest, FREEZE


def compare(batches, keys):
    if read(FREEZE) != manifest():
        raise ValueError("Frozen search source mismatch")
    receipts = {}
    with TemporaryDirectory(dir=TEMP, prefix="layout18-replay-") as temp:
        path = Path(temp)
        for batch in batches:
            base = BASE / batch
            folder = path / batch
            for k in ("runs", "issued", "candidates"):
                (folder / k).mkdir(parents=True)
            for args in read(base / "study.json")["jobs"]:
                key = args[0]
                if keys and key not in keys and batch + "/" + key not in keys:
                    continue
                original = read(base / "runs" / (key + ".json"))
                if batch not in {"pilot", "revision"}:
                    execute(folder, *args)
                    new = read(folder / "runs" / (key + ".json"))
                    if fingerprint(new) != fingerprint(original):
                        raise ValueError(f"Study changed {batch} {key}")
                    for label in original["keys"]:
                        old = read(base / "issued" / (label + ".json"))
                        repeated = read(folder / "issued" / (label + ".json"))
                        if fingerprint(old) != fingerprint(repeated):
                            raise ValueError("Final geometry changed " + label)
                    receipts[batch + "/" + key] = {"mode": "regenerated", "hash": fingerprint(new)}
                else:
                    for label in original["keys"]:
                        r = read(base / "issued" / (label + ".json"))
                        errors, metrics, _ = reassess(
                            original["approved"], r["case"], r["plan"], r["organization"]
                        )
                        if errors or fingerprint(metrics["hospital"]) != fingerprint(r["review"]):
                            raise ValueError("Archived geometry failed recheck " + label)
                        receipts[batch + "/" + key] = {"mode": "reread", "hash": fingerprint(r["plan"])}
                print(batch, key, receipts[batch + "/" + key]["mode"], flush=True)
    if keys and len(receipts) != len(keys):
        raise ValueError("Missing or ambiguous trial identifiers")
    return receipts


def main():
    keys = sys.argv[1:]
    batches = ("baseline", "pilot", "revision", "ablation", "showcase", "holdout", "refine")
    if not keys:
        # A small representative set, including the historical failure.
        keys = ["original-Marked", "aligned-Base", "semantic-94", "mlp-Medium"]
    result = compare(batches, [] if keys == ["all"] else keys)
    if len(sys.argv) == 1:
        path = BASE / "replay.json"
        if path.exists() and read(path) != result:
            raise ValueError("Reproduced results differ from reference")
        if not path.exists():
            write(path, result)


if __name__ == "__main__":
    main()
