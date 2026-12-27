"""Read back actual metric receipts. Keep raw coordinates outside the source tree."""
from landing import WORK, HERE, sys, json, replay, inputs
sys.path.insert(0, str(HERE))


def review(path,n,*,variant=0,figure=None):
    from verify import evaluate
    p,base = inputs(n,variant)
    q = json.loads(path.read_bytes())
    result = evaluate(p,q["graph"],q["sizes"],q["placement"],q["pitch"],q["seed"],q["staff_nodes"],
                      assembled=q.get("assembled"),original=base["graph"])
    if figure:
        from draw import render
        render(p,q["graph"],result,HERE/figure)
    return result


if __name__=="__main__":
    src = WORK/sys.argv[1]
    n = int(sys.argv[2])
    for path in sorted(src.glob("*.json")):
        if not path.stem.isnumeric() or "boxes" not in json.loads(path.read_bytes())["placement"]:
            continue
        dest = src / ("review-"+path.name)
        if not dest.exists():
            result = review(path,n)
            replay.save(dest,result)
        result = json.loads(dest.read_bytes())
        print(path.stem,result["summary"],flush=True)
