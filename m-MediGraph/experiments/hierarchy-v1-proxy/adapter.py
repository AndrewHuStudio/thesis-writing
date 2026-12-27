"""Schema-neutral adapter. Pending taxonomy review and signed experimental protocol.
No import-time IO; pure transformation only.
"""
from dataclasses import replace
from collections import Counter
import numpy as np

FIELDS=('type','level','known','scope','functional_zone')
PROXY_NODE_KEYS={'space_id','name','type','level','known','scope','functional_zone','department_instance_id','group_key','derivation_evidence'}
PROXY_EDGE_KEYS={'source','target','rule','family','kind'}
def check_proxy_nodes(proxy, ids, vocab):
    # Unknown is a reserved missing value from existing taxonomy. Never infer geometry/order/labels.
    if len(proxy['nodes']) != len(ids):
        raise ValueError('Incomplete proxy inventory')
    rows={}
    for row in proxy['nodes']:
        if set(row)-PROXY_NODE_KEYS:
            raise ValueError('Unexpected proxy-node field')
        ident=row['space_id']
        if ident in rows:
            raise ValueError('Duplicate proxy node')
        if row.get('department_instance_id') is not None:
            raise ValueError('Pilot schema has no explicit briefs for department instance')
        for key in FIELDS:
            value=row[key]
            if value!='unknown' and value not in vocab[key]:
                raise ValueError(f'Out-of-vocabulary {key}')
        rows[ident]=row
    if set(rows)!=set(ids):
        raise ValueError('Proxy inventory IDs differ from frozen rows')
    return [rows[i] for i in ids]

def compose_proxy(ids,proxy,index,build_edges,space_class,rule_families):
    blocks=index['blocks']; vocab={k:set(blocks[k]['codes']) for k in FIELDS}
    rows=check_proxy_nodes(proxy,ids,vocab)
    nodes=np.zeros((len(ids),index['shape'][1]),dtype=np.uint8)
    spaces=[]
    for i,row in enumerate(rows):
        fields=[row[k] for k in FIELDS]
        spaces.append(space_class(*fields))
        for k,value in zip(FIELDS,fields):
            b=blocks[k]
            if value in b['codes']:
                nodes[i,b['start']+b['codes'].index(value)]=1
    generated,_=build_edges(spaces)
    generated=tuple(tuple(e) for e in generated)
    where={ident:i for i,ident in enumerate(ids)}
    proposed=[]
    for e in proxy['edges']:
        if set(e)!=PROXY_EDGE_KEYS or e['kind']!='design_prior' or rule_families.get(e['rule'])!=e['family']:
            raise ValueError('Invalid design-prior edge metadata')
        a,b=sorted((where[e['source']],where[e['target']]))
        if a==b:raise ValueError('Unexpected self-edge')
        proposed.append((a,b,e['rule']))
    if len(set(proposed))!=len(proposed) or sorted(proposed)!=sorted(generated):
        raise ValueError('Proxy graph differs from existing rules recomputed on allowed semantics')
    return nodes,generated

def bind_frozen(plan,proxy,index,build_edges,space_class,rule_families):
    x,edges=compose_proxy(plan.space_ids,proxy,index,build_edges,space_class,rule_families)
    # Only preserve frozen supervision as labels, never rederive from sidecar/proxy.
    return replace(plan,node_features=x,prior_edges=edges)

def graph_summary(plan,rule_families):
    n=len(plan.space_ids); d=np.zeros(n,dtype=np.int64)
    p=set(plan.positive_pairs); q=set(plan.negative_pairs)
    families=Counter(); overlap=Counter()
    for i,j,r in plan.prior_edges:
        d[i]+=1;d[j]+=1; families[rule_families[r]]+=1
        overlap['positive' if (i,j) in p else 'negative' if (i,j) in q else 'unknown']+=1
    return {'nodes':n,'edges':len(plan.prior_edges),'density':len(plan.prior_edges)/max(1,n*(n-1)/2),
            'isolated':int((d==0).sum()),'degree_mean':float(d.mean()),'degree_max':int(d.max()),
            'family_counts':dict(families),'label_overlap':dict(overlap)}


