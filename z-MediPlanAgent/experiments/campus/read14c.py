"""Check a completed 14C stage from a fresh process. No solver invocation."""
from .replay14c import *
from tools.traffic_design import candidates
from tools.demand13 import verified
from math import isclose
from itertools import combinations
def report(n):
    intact()
    db=Store(root/'study.sqlite3')
    states=db.describe([BRIEF,ORG,STUDY,FLOOR])
    status={k:dict(revision=v[0],obsolete=v[2]) for k,v in states.items()}
    p=verified(states[BRIEF][1])
    assert p['problem']['brief']['balance']==read(archive/'isolated/proof.json')['balance']
    assert p['problem']['rooms']==b['problem']['rooms']
    assert candidates(p)==candidates(b)
    evidence=[]
    for j in range(1,n+1):
        o=db.read_revision(ORG,j)[0]
        s,expired,_=db.read_revision(STUDY,j)
        u=s['search'][0]['solver']
        g=o['graph_preview']['graph']
        test=read(root/f"projection{j}.json")
        assert o['intent']['binding']==test['binding']==s['intent']['binding']
        assert s["sources"][ORG]==j
        assert fingerprint(g)==fingerprint(u['compiled'])==test['graph']
        if j==2:
            assert o['intent']['respond_to']['receipt']==evidence[0]['receipt']
        q=u['coarse'];local=u.get('locals',{})
        meta=dict(revision=j,obsolete=expired,receipt=fingerprint(s['response']),graph=test['graph'],
                  nodes=len(g['nodes']),relations=len(g['relations']),binding=test['binding'],
                  coarse=q['status'],coarse_seconds=q['seconds'],seed=q['seed'],
                  local=len(local),with_inventory=sum('verified' in z['status'] for z in local.values()),
                  attempted=[dict(turn=t['turn'],stage=t.get('stage'),status=t['position']['status'],
                        aggregate=t.get('aggregate_area'),errors=t.get('errors'),time=t['position'].get('deterministic'),
                        contacts=t.get('contacts',{}).get('status')) for t in u["events"]],
                  errors=s['trials'][0]['errors'],clinical=s.get('clinical_review',[]))
        if "state" in q:
            rects=q["state"]
            area=lambda r:(r[2]-r[0])*(r[3]-r[1])/100
            care=rects["_CARE_CARE05_0"]
            meta.update(care_outer=[(care[j+2]-care[j])/10 for j in [0,1]],macro_count=len(rects),
                        macro_area=round(sum(area(r)for r in rects.values()),2),gates=q.get("gates"),
                        public_area=round(sum(area(r)for k,r in rects.items() if not k.startswith('_')),2))
            assert all(any(a[i+2]<=b[i] or b[i+2]<=a[i] for i in [0,1]) for a,b in combinations(rects.values(),2))
        evidence.append(meta)
    if states[FLOOR][0]:
        f=states[FLOOR][1]
        assert not states[FLOOR][2] and f["delivery"]["concept_binding"]==test["binding"]
        assert set(p['problem']['rooms'])<=set(f['plan']['boxes'])
        assert f['delivery']['assessment_sha256']==fingerprint(s['trials'][0]['check'])
    result=dict(offline=True,versions=status,candidates=len(candidates(p)),prior=fingerprint(candidates(p)),
                studies=evidence,room_count=len(p['problem']['rooms']))
    dump(f'readback{n}',result)
    print(json.dumps(result,ensure_ascii=False)[:4200])
    intact()
if __name__=='__main__':report(int(sys.argv[1]))
