# Geometry v1 — pilot 01, independent validation-only
Frozen Phase-06 split SHA = 960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72. 88 train plans / 83 groups; 10 validation plans / 10 groups; no test scoring. One seed 20261207, two epochs, hidden=32, Adam lr=.001, same 828 validation candidate budget, 824 positives / 1784 verified pairs, fractional cutoff ties. This is a new, deliberately **nonformal** exploratory comparison (not Phase09). Reproduce from m-MediGraph with `..\.venv\gcn-win\Scripts\python.exe experiments\geometry-v1-pilot\pilot.py --epochs 2 --out experiments\geometry-v1-pilot\run02`. Choose fresh output, no overwrite. Archive records hashes of consumed sidecars and all metric histories; no deployable checkpoint.
 
Design proxy assumes a known inventory of type and level from retrospective examples; it is not a verified prospective task-book evaluation. Mask all other 74D columns and rebuild rule graph from only allowed fields. Resulting design graph has zero edges, so GCN and MLP coincide exactly for fixed seed; **no test of graph-message benefit**. Historical morphology prior: area share of summed annotated polygons (not building area), oriented aspect, compactness, rectangularity; one group contributes one per-type median. Leave one full training source group out for each training vector including its bin thresholds. Validation uses only training sources. Three train-fit bins plus missing as binary one-hot (existing Frequency exact-signature packbits + use backoff; no raw float conversion). Type-conditioned prior introduces a domain-based representation / inductive bias, not individual room position or shape. Replacing target retrospective scope/zone and graph has no effect on masked design inputs; validation raw geometry is read only after both design matrices are built. Candidate and both label lists verified identical. No physical metres, true coordinates, wall/door or actual access used as features. 
   
Retrospective: all original 74D semantics/graph plus target geometry bins or original features alone; this **recognizes already-known geometry**, not design prediction. No direct access/door relations from sidecar. The same candidate budget, reviewed labels, rank ties, unknown pair policy and model family across arms. 
   
Validation micro/source-macro recall @N:
| Protocol | Frequency | MLP | GCN |
|---|---:|---:|---:|
| design masked | 11.46/23.76% | 9.87/25.45% | 9.87/25.45% |
| design historical prior | 11.43/23.83% | 14.20/27.25% | 14.20/27.25% |
| retrospective semantic | 16.66/26.09% | 10.22/23.88% | 13.48/21.84% |
| retrospective geometry | 14.21/25.77% | 11.32/26.28% | 13.77/23.51% |

Pilot demonstrates executable data adapter and controlled distinctions. No claim of improvement beyond this run, nor superiority, inferential certainty, or deployment. Source geometry quality varies; overlapping polygons remain unchanged and ratios describe annotations only. No calibrated dimensions. Next: establish design-time typed relation graph from task/confirmed concept, check actual task-book inventory schema, verify target-geometry substitution invariance end-to-end, add A/B/C stratified and Frequency backoff support diagnostics, fix protocol prior to full three-seed train/val; only then evaluate test once. No model or original frozen dataset edited.
## Extended run: validated three seeds x ten epochs
All three runs `run10-20261207`, `run10-20261208`, `run10-20261209` completed with identical code SHA 01afc999a645db0986a5cfe905851b2d63d7fdf2718e4bfb8788e58c870c79e4 and exact source-sidecar hashes. `summary10.json` produced by `aggregate.py` archives seed-specific metrics, source and A/B/C stratum aggregation, unknown share/AP and seed sample standard deviations. Same original 88/10 split, N-budget 828, labels, models, 10 epochs each neural variant, hidden 32, run seeds 20261207/08/09. Checkpoint selected on maximum validation micro recall, earliest tie. No held-out-test inference; no external calls; no deployment.
 
Validation mean ± sample seed SD, percentages:
 
| Protocol | F micro / source macro | MLP micro / source macro | GCN micro / source macro |
|---|---|---|---|
| design masked | 11.46±0 / 23.76±0 | 16.63±0.65 / 31.55±0.97 | 16.63±0.65 / 31.55±0.97 |
| design historical prior | 11.43±0 / 23.83±0 | 16.15±0.20 / 30.82±0.46 | 16.15±0.20 / 30.82±0.46 |
| retrospective semantic | 16.66±0 / 26.09±0 | 12.61±1.31 / 24.83±3.64 | 15.80±1.42 / 25.51±1.32 |
| retrospective geometry | 14.21±0 / 25.77±0 | 14.66±0.33 / 28.19±0.56 | 17.00±1.71 / 26.84±1.69 |
 
Design prior coverage (validation low/mid/high/missing): area share 0/393/435/0; aspect 28/699/101/0; compactness 51/561/216/0; rectangularity 828/0/0/0 (discretization degenerates at repeated quantiles + history medians). Retrospective geometry 186/328/314/0, 313/222/293/0, 249/351/228/0, 795/0/33/0. No target train/test leakage claim is limited to this adapter: target sidecar geometry is not an argument of the design transform, target retrospective semantic fields and old graph can be perturbed without changing masked output, and the in-memory synthetic target geometry mutation leaves the design transform unchanged. This is not an actual task-book or end-to-end MediPlan deployment test. Graph edge count train/val = 0/0 in both design settings, 22133/2025 retrospective. The original exploratory upward trend at 2 epochs does NOT persist with 10 epochs: the historical shape prior did not improve the design proxy across the three initialization runs. Retrospective known geometry descriptively raises MLP/GCN mean recall but lowers Frequency; no inference of design-stage value. Seed dispersion is not a confidence interval, no significance claim. No protocol tuning based on these results.
