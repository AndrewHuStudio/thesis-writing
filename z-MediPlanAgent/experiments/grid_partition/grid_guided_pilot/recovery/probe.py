from search import *

ids = {x["draw"] for x in json.loads((ROOT / "diagnosis.json").read_bytes())}
for i, r, g, t in draws():
    if i in ids:
        z = partition(t, r, g, True)
        fail, parts, zone = place(t, z, r, g, True, "feedback", s := Counter())
        if not fail or fail != max(members, key=lambda k: len(members[k])):
            print(i, fail, s["recut"], s["expanded"])
