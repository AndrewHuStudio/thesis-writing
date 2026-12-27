import unittest,sys
from dataclasses import dataclass,replace
from pathlib import Path
import numpy as np
from adapter import bind_frozen,compose_proxy,graph_summary
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'data_processing'))
from prior_rules_p1 import Space,build_edges,RULE_FAMILY
from semantics_p1 import read_json,DATASET
INDEX=read_json(DATASET/'features/node_features_index.json')
@dataclass
class Plan:
    space_ids:tuple
    node_features:object
    prior_edges:tuple
    positive_pairs:tuple
    negative_pairs:tuple
def example():
    ids=('X12','R4')
    def row(i,t,z):return dict(space_id=i,name=t,type=t,level='room',known='confirmed',scope='outpatient',functional_zone=z,department_instance_id=None,group_key=None)
    rows=[row(ids[0],'consultation','Z02'),row(ids[1],'storage','Z02')]
    edges=build_edges([Space(*[r[k] for k in ('type','level','known','scope','functional_zone')]) for r in rows])[0]
    assert len(edges)>0
    proxy=dict(nodes=list(reversed(rows)),edges=[dict(source=ids[i],target=ids[j],rule=r,family=RULE_FAMILY[r],kind='design_prior') for i,j,r in edges])
    orig=Plan(ids,np.ones((2,74)),((0,1,'backbone'),),((0,1),),())
    return orig,proxy
class AdapterTest(unittest.TestCase):
    def run_adapter(self,p,proxy):return bind_frozen(p,proxy,INDEX,build_edges,Space,RULE_FAMILY)
    def test_noninterference(self):
        p,q=example(); a=self.run_adapter(p,q)
        mutant=replace(p,node_features=np.random.default_rng(1).integers(0,2,(2,74)),prior_edges=(),positive_pairs=(),negative_pairs=((0,1),))
        b=self.run_adapter(mutant,q)
        np.testing.assert_array_equal(a.node_features,b.node_features)
        self.assertEqual(a.prior_edges,b.prior_edges)
        self.assertEqual(b.positive_pairs,mutant.positive_pairs)
        self.assertEqual(b.negative_pairs,mutant.negative_pairs)
    def test_forbidden_source_fields(self):
        p,q=example();q['nodes'][0]['polygon_px']=[0,1]
        with self.assertRaises(ValueError):self.run_adapter(p,q)
    def test_forged_direct_edge(self):
        p,q=example();q['edges'][0]['kind']='direct_access'
        with self.assertRaises(ValueError):self.run_adapter(p,q)
    def test_order_and_graph_audit(self):
        p,q=example();a=self.run_adapter(p,q);q['nodes'].reverse();b=self.run_adapter(p,q)
        np.testing.assert_array_equal(a.node_features,b.node_features)
        self.assertEqual(graph_summary(a,RULE_FAMILY)['edges'],1)
        self.assertEqual(graph_summary(a,RULE_FAMILY)['label_overlap'],{'positive':1})
if __name__=='__main__':unittest.main()

