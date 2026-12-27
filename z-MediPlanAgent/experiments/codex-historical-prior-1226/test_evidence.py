"""Fixed-batch evidence integrity. Run after generation, assessment and preview."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE/"geometry"


def load(path):
    return json.loads(path.read_bytes())


def test_same_budget_solver_reads_and_result_hashes():
    batch = list(ROOT.glob("*/registration.json"))
    assert len(batch)==12
    commission, controls, seeds = set(),set(),set()
    for path in batch:
        reg = load(path)
        arm = reg["arm"]
        commission.add(reg["commission"])
        controls.add(json.dumps(reg["solver_control"],sort_keys=True))
        data = (path.parent/"attempts.json").read_bytes()
        assert reg["results_sha256"]==sha256(data).hexdigest()
        rows = json.loads(data)
        assert len(rows)==4
        for i,r in enumerate(rows):
            assert r["seed"]==reg["seed"]+1009*i
            seeds.add((arm,r["seed"]))
        assert reg["status"]=="blocked" and not reg["llm_calls"] and not reg["paid_yuan"]
        reads = [(k,v) for k,v in reg["typed_reads"] if v is not None]
        if arm in "CD":
            choice = reg["reviews"]["layout"][0]
            assert choice["aspect_reference"]=="q1" and choice["action"]=="prefer"
            assert reads==[("hall",{"aspect":choice["statistic"]["source_quantiles"][1]})]*8
        else:
            assert not reads
    assert len(commission)==len(controls)==1 and len(seeds)==48


def test_no_matched_success_or_invented_diversity():
    result = load(ROOT/"assessment.json")
    assert [r["image"] for r in result["verified"]]==["A-17.png","A-3045.png","C-19.png"]
    assert all((ROOT/r["image"]).stat().st_size>0 and r["columns"]>0
               and r["verified_openings"]==r["openings"] and r["max_deviation"]<=.12
               and len(r["indoor_m"])==7 and len(r["gates"])==5 and not r["access"]["issues"]
               and r["clinical_records"]==6 for r in result["verified"])
    pairs = load(ROOT/"diversity.json")["pairs"]
    assert len(pairs)==3 and all(p["isomorphic"]["trunk"] and p["passed"] for p in pairs)
    intermediate = sum(result["first_stage"].values(),[])
    assert (sum(x["distinct"] for x in intermediate),len(intermediate))==(9,11)
    assert Counter(v for x in intermediate for v in x["fit"].values())==dict(closer=7,same=8,further=7)
    outcomes = result["post_generation"]
    assert len(outcomes)==3 and sum("changed" in r for r in outcomes)==2
    assert sum(r["ratios"][0]!=r["ratios"][1] for r in outcomes if "changed" in r)==1


def test_preview_has_no_raw_context_or_coordinates():
    from disclosure_preview import preview
    data = preview()
    assert data == load(HERE/"disclosure_preview.json")
    assert not data["sent"] and not data["approved"]
    case = data["case"]
    assert len(case["spaces"])==16 and len(case["entrances"])==5
    assert len(case["planned_journeys"])==7 and len(case["required_walls"])==4
    text = json.dumps(data,ensure_ascii=False)
    assert text.isascii()
    assert not re.search(r'([A-Z][0-9]{2}:|[a-f0-9]{16}|point|cases|archive|polygon|path|http|credential|name)',text)
    assert all(re.fullmatch(r'R[0-9]{2}',k) for k in case["spaces"])
