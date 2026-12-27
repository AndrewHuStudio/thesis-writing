from search import *


def run(mode):
    start = perf_counter()
    fingerprint = hashlib.sha256()
    arms = [[], []]
    counts = [Counter(), Counter()]
    stats = [Counter(), Counter()]
    for i, plate, grid, tree in draws():
        fingerprint.update(repr((plate, grid, tree)).encode())
        pair = [partition(tree, plate, grid, flag) for flag in (False, True)]
        for flag, zones in enumerate(pair):
            status = stage(zones, plate)
            counts[flag][status] += 1
            if status != "coarse":
                continue
            if pair[0] != pair[1]:
                counts[flag]["changed"] += 1
            local = Counter()
            fail, parts, z = place(tree, zones, plate, grid, flag, mode, local)
            stats[flag].update(local)
            if fail:
                counts[flag][fail] += 1
                continue
            counts[flag]["complete"] += 1
            arms[flag].append(
                dict(
                    draw=i,
                    parts=parts,
                    zones=z,
                    grid=grid,
                    plate=plate,
                    study_dimensions=design,
                    changed=pair[0] != pair[1],
                    recut=z != zones,
                    stats=local,
                )
            )
    assert (
        fingerprint.hexdigest()
        == json.loads((OUT / "trial/area/starts.json").read_bytes())["tree_digest"]
    )
    for a in arms:
        print(mode, len(a), [v["draw"] for v in a if v["changed"]], flush=True)
    print(counts, stats, perf_counter() - start, flush=True)
    write(
        ROOT / (mode + ".json"),
        dict(
            arms=arms,
            counts=counts,
            stats=stats,
            seconds=perf_counter() - start,
            source=digest,
            tree=fingerprint.hexdigest(),
            tries=2 * TRIES,
            seed=SEED,
        ),
    )


if __name__ == "__main__":
    run(sys.argv[1])
