"""Cross-check the contact certificate without the dynamic program."""
from itertools import product
from pathlib import Path
import json

from perimeter import connected_run


def test_ends():
    # A continuing strip visible along the negative X wall, then a gap.
    boxes = dict(host=[0,0,30,28],below=[0,-55,52,0],above=[0,28,42,79],
                 breakaway=[0,82,60,160])
    assert connected_run(boxes,"host",0) == (134,51)
    assert connected_run(boxes,"host",2) == (28,0)


def test_perimeter():
    manifest = json.loads((Path(__file__).parent/"checkpoints/09.json").read_bytes())
    for arm,case in manifest["measured"].items():
        p = case["perimeter"]
        assert p["receiver_spec"]["cap"]==150 and p["receiver_spec"]["short"]==2.4
        assert p["receiver_spec"]["aspect"]==20
        sizes = [(a,b) for a in range(26,628) for b in range(26,628)
                 if 1600 <= (a-2)*(b-2) <= 15000 and max(a,b)-2 <= 20*(min(a,b)-2)]
        assert max(2*(a+b) for a,b in sizes)==1142==p["max_perimeter_dm"]
        assert len(p["details"])==10 and list(p["other_contacts_dm"].values())==[18]*7
        spans = [(min(v["lengths_dm"].values()),18+v["tail_min_dm"],18)
                 for v in p["details"].values()]
        # Independently assign zero/one/two clipped ends to each of the ten runs.
        possibilities = [126+sum(row[i] for row,i in zip(spans,mask))
                         for mask in product(range(3),repeat=10) if sum(mask)<=4]
        bound = min(possibilities)
        assert bound==p["with_tails_dm"] and bound>1142
        if arm=="recess":
            assert p["lower_bound_dm"]<=1142<bound
        print(arm,len(possibilities),bound,1142,bound-1142)


if __name__=="__main__":
    test_ends()
    test_perimeter()
