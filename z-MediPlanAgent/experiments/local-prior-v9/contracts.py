from pathlib import Path
import json
P=Path(__file__).resolve().parent
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
src={'street':P/'assembly/street/contract.json','central':P/'objective_corrected/central/contract.json','court':P/'assembly/court/contract.json','module':P/'assembly/module/contract.json'}
base=read(P/'module/contract.json')
out=dict(schema='mediplan.design_concept_experiment.v9',original_task=base['task'],task_hash=base['task_hash'],source='research assistant proposed building concepts; not production autonomous LLM',solver='layout_engine.coordination_graph.coordinate / layer_search.assess',constraints='same 46 rooms, four original entrance anchors, original nonpublic hard relations and clinical area policy, public graph changes separately annotated, public openings ≥2.4m; true width and structural compliance independent final review',arms={k:read(p) for k,p in src.items()},limitations='exploratory second-stage local inventory common to all; central revised third-stage common envelope objective; no production use or claims of full acceptance')
(P/'concept_contracts.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print('contracts',len(out['arms']))
