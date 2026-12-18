"""Second frozen synthetic holdout, compare normal exploration with restricted thresholds."""

import sys
from hashlib import sha256
from datetime import datetime, timezone
from secrets import token_hex
from concurrent.futures import ProcessPoolExecutor, as_completed

from .holdout import construct, snapshot, SOURCE
from .run import experiment, ROOT, get, write, fingerprint
from .relay import commission_trial
from .audit import verify

STRATA = [
    (2, 2, "cut"),
    (3, 3, "skew"),
    (4, 3, "arc"),
    (6, 3, "courts"),
    (8, 3, "plain"),
    (10, 3, "plain"),
    (11, 3, "cut"),
    (12, 3, "plain"),
]


def digest():
    files = snapshot()
    for name in ("audit", "relay", "paired"):
        p = SOURCE / "experiments/layout07bf" / (name + ".py")
        files[p.relative_to(SOURCE).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return files


def freeze(dest):
    dest.mkdir(exist_ok=False, parents=True)
    files = digest()
    write(
        dest / "lock.json",
        dict(
            source=fingerprint(files),
            files=files,
            strata=STRATA,
            created=datetime.now(timezone.utc).isoformat(),
            rule="Run both arms on each programme with identical inputs. All failures count. "
            "Reopen all eligible outputs. Report each arm separately, rank one by the existing score, "
            "record staff via hall, soiled / clean overlap and patient longest journeys.",
        ),
    )
    seed = token_hex(24)
    plans = {f"V{i:02}": construct(seed + str(i), s) for i, s in enumerate(STRATA, 1)}
    write(
        dest / "seeds.json",
        dict(
            seed=seed,
            sampled=datetime.now(timezone.utc).isoformat(),
            hashes={k: fingerprint(c) for k, c in plans.items()},
        ),
    )
    write(dest / "inputs.json", plans)


def confirm(dest):
    lock = get(dest / "lock.json")
    assert digest() == lock["files"] and fingerprint(digest()) == lock["source"]
    inputs = get(dest / "inputs.json")
    seeds = get(dest / "seeds.json")
    for j, s in enumerate(STRATA, 1):
        name = f"V{j:02}"
        assert (
            fingerprint(inputs[name])
            == seeds["hashes"][name]
            == fingerprint(construct(seeds["seed"] + str(j), s))
        )
    assert len({fingerprint(c["project"]["layout_site"]) for c in inputs.values()}) == len(STRATA)
    return inputs


def run(dest, mode, name, case):
    assert digest() == get(dest / "lock.json")["files"]
    folder = dest / mode / name
    if folder.exists():
        assert get(folder / "input.json") == case and (folder / "result.json").exists()
        return verify(folder)
    if mode == "relay":
        return commission_trial(((dest / "relay").relative_to(ROOT), name, case))
    experiment(folder, case)
    return verify(folder)


if __name__ == "__main__":
    dest = ROOT / sys.argv[1]
    if not dest.exists():
        freeze(dest)
    tasks = confirm(dest)
    result = {}
    with ProcessPoolExecutor(max_workers=5) as pool:
        jobs = [
            pool.submit(run, dest, mode, name, case)
            for name, case in reversed(tasks.items())
            for mode in ("standard", "relay")
        ]
        for future in as_completed(jobs):
            k, v = future.result()
            result[k] = v
            write(dest / "audit.json", result)
    confirm(dest)
    assert len(result) == 2 * len(STRATA)
    for k, case in tasks.items():
        assert get(dest / "standard" / k / "input.json") == case == get(dest / "relay" / k / "input.json")
