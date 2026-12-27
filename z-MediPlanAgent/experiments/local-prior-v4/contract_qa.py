from partition import *
from jsonschema import Draft202012Validator
schema=read(P/'concept.schema.json');Draft202012Validator.check_schema(schema)
v=Draft202012Validator(schema);r={}
for n in ['chain','ring']:
 c=read(P/(n+'_contract.json'));v.validate(c)
 assert c['task_sha']==fingerprint(TASK)
 assert c['intent']['public_graph']==c['proposal']['links']
 assert c['intent']['clinical_groups']==c['proposal']['units']
 assert c['intent']['outdoor_reserved']==[]
 assert set(c['reference_case_ids'])<=set(x['sid'] for x in read(P/'history_scan.json'))
 org=read(P/f'{n}_local_generic.json')['topology'];sk.check_program(TASK,org['intent'])
 r[n]=dict(schema_valid=True,actual_topology_checked=True,task_immutable=True,reference_train_only=True,declared_outdoor=[])
write('contract_qa.json',r);print(r)

