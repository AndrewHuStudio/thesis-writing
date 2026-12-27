"""Real terminal rooms along each shared receiver. No guessed service windows."""
from grow import *
from layout_engine.traffic import OPENINGS


def terminals(d, hosts):
    return {k for e in d["graph"]["relations"] if e["level"]=="must" and e["type"] in OPENINGS|{"wall"}
            and {e["a"],e["b"]}&set(hosts) for k in (e["a"],e["b"]) if not k.startswith("@")}


def check(tag,label,source,index):
    p,d,groups = read193(tag)
    prev = json.loads((WORK/source/f"{index}.json").read_bytes())
    net = d["staff_network"]
    directory = WORK/label
    directory.mkdir(exist_ok=False)
    keys = set(net["nodes"])
    other = set(net["skeleton"])-set(net["public"])
    terms = terminals(d,keys)
    close = terminals(d,terms)
    for j,extras in enumerate([terms,terms|{k for k in close if k in p["rooms"]},
                               terminals(d,keys|other),terminals(d,keys|set(net["skeleton"]))]):
        result = project(p,d,groups,prev,fix=True,extras=extras)
        record(directory,j,result)


if __name__=="__main__":
    check(*sys.argv[1:])
