"""Do not lock a work endpoint before embedding both original service fronts."""
from allocate import *


def extend(p,d,groups,prev,folder,mode,budget=.5):
    net=d["staff_network"]
    tree=nx.Graph(net["connections"])
    root=net["root"]
    original=prev["placement"]["state"]
    patients = {groups[r]["h"]["patient"] for r in prev["selected"]}
    chosen = {groups[r]["h"]["staff"] for r in prev["selected"]}
    # Fixed conditional trials always release the target receiving branch
    # and any work-only hints. No old floor layout is used as an input.
    for i,u in enumerate(groups):
        if u in prev["selected"]:
            continue
        h = groups[u]["h"]
        extras = {h["patient"],*nx.shortest_path(tree,root,h["staff"])}
        if mode=="base":
            retain = original
        elif mode=="gates":
            retain = {k:r for k,r in original.items() if k in patients|chosen|set(prev["selected"])}
        elif mode=="patient":
            retain = {k:r for k,r in original.items() if k not in net["public"] or k in patients}
        else:
            raise ValueError(mode)
        frame = prev | dict(placement=dict(state=retain))
        q = project(p,d,groups,frame,fix=True,staff=False,public=False,counters=False,add=[u],
                    extras=extras,budget=budget)
        record(folder,i,q)


if __name__=="__main__":
    tag,source,label,mode = sys.argv[1:5]
    p,d,groups = read193(tag)
    out=WORK/label
    out.mkdir(exist_ok=False)
    prev=json.loads((WORK/(source+".json")).read_bytes())
    extend(p,d,groups,prev,out,mode,float(sys.argv[5]))
