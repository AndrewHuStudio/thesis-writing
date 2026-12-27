"""Count paired cut changes and where they leave the pipeline."""
from paired import OUT, sys, json, p, u, b, cross, draws, partition, write

def stage(zones, plate):
    if any(p.rim(zones[k], plate, g) < 0.65 * u for k, g in b["entrance"].items()):
        return "entrance"
    if any(p.span(zones[h], zones[t]) < 0.55 * u for h, t in cross):
        return "contact"
    return "coarse"

if __name__ == "__main__":
    root = OUT / sys.argv[1]
    differences = []
    for i, plate, grid, tree in draws():
        a, z = (partition(tree, plate, grid, mode) for mode in (False, True))
        if a != z:
            differences.append(dict(draw=i, area=stage(a, plate), axis=stage(z, plate),
                                    changes={k: [a[k], z[k]] for k in a if a[k] != z[k]}))
    done = []
    for tag in ("area", "axis"):
        folder = root / tag
        starts = json.loads((folder / "starts.json").read_bytes())
        done.append({item["draw"]: json.loads((folder / f"check-{item['draw']}.json").read_bytes())
                     for item in starts["bases"]})
    print(len(differences), sum(d["area"] == d["axis"] == "coarse" for d in differences),
          sum(d["area"] != d["axis"] for d in differences), done[0] == done[1])
    write(root / "cut_changes.json", dict(changes=differences, same_receipts=done[0] == done[1]))
