"""Independent offline checks of versions and real stored responses."""
from .frozen14b import *
from core.store import Store
from tools.group_brief import BRIEF, ORG, STUDY, FLOOR
from tools.demand13 import verified
from layout_engine.reservation_proof import InterfaceProof


def inspect_run():
    path=work/"isolated"/"store.sqlite3"
    db=Store(path)
    states=db.describe([BRIEF,ORG,STUDY,FLOOR])
    verified(states[BRIEF][1])
    assert not states[FLOOR][0]
    rows=[]
    for j in (1,2):
        o=db.read_revision(ORG,j)[0]
        study,stale,_=db.read_revision(STUDY,j)
        x=study["response"][0]["feedback"]["structure"]
        certificate=read(work/f'certificate{j}.json')
        assert certificate["included"][0]=='INFEASIBLE'
        assert all(t[0]=='OPTIMAL'for t in certificate['leave_one_out'].values())
        f=frozen(j)
        assert x["binding"]==o["intent"]["binding"] and x["organization_revision"]==j
        assert fingerprint(study['search'][0]['solver']['compiled'])==f["graph"]==x["conflicts"][-1]["graph"]
        assert fingerprint(study['search'][0]['solver']['geometry_input'])==f["form"]
        assert o["intent"]["ranked"]==hist[ORG,j]['intent']['ranked']
        if j==2:assert o['intent']['respond_to']['receipt']==rows[0]['response']
        rows.append(dict(revision=j,stale=stale,graph=f['graph'],response=fingerprint(study['response']),diagnosis=x,
                         old_binding=f['binding'],trial_status=study['report'][0]['attempts'][0]['coarse']))
    return dict(versions={k:v[0]for k,v in states.items()},history=rows)


def confirm():
    for j in (1,2):
        p=InterfaceProof(setup(j))
        keys=read(work/f'certificate{j}.json')['core']
        assert p.check(keys,j==2,1.5)[0]=='INFEASIBLE'
        for k in keys:
            assert p.check([z for z in keys if z!=k],j==2,2)[0]=='OPTIMAL',k
        if j==2:
            w=read(work/'width.json')
            for t,expected,_ in w['trace'][-2:]:
                p.caps[w['unit']]=t
                assert p.check(keys,True,1.5)[0]==expected
        print('certified',j,len(keys))


if __name__=="__main__":
    if sys.argv[1:]==['check']:confirm()
    else:
        out=inspect_run()
        print(out['versions'])
        save('readback',out)
    assert sealed()
