"""Source-only organization evidence for the existing SoftNet input slots."""
from collections import Counter, defaultdict
from copy import copy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import re
import sys
import unicodedata

import numpy as np
from scipy.special import expit
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "codex-gcn-independent-audit-1226"))
from inputs import C, S, X, read
import mechanism
from build import department, SUPPORT, CIRC
from evaluation.relation_metrics import rank_weights
from models.relation import pair_key
from semantics_p1 import extract_space, index_names

RULES = read(C.DATASET / "semantic_decisions.json")
NAMES = index_names(RULES["name_review"])
WORDS = {
    "wait": "候诊|候检|候药|等候|待合|waiting",
    "staff": "医护|医生|护士|职工|医师|医务|工作人员|医办|护办|医厕|staff",
    "dirty": "污|医废|废物|垃圾|废弃",
    "clean": "清洁|洁净|无菌|消毒|洁物|洁库",
    "logistics": "后勤|配送|物流|收发|物资",
    "tech": "医技|检验|化验|超声|影像|放射|采血|内镜|检查",
    "pharmacy": "药房|药剂|取药|配药|药库",
    "public": "公共|门诊大厅|主入口|服务台|导医|挂号|收费",
    "spine": "医疗主?街|医院街|门诊大厅|中心厅|中心大厅|主通道|中庭",
    "child": "儿童|儿科|小儿|新生儿|儿保|母婴",
    "female": "妇|产科|女",
    "male": "男",
    "emergency": "急诊|急救|抢救",
    "infectious": "隔离|感染|发热|传染",
    "accessible": "无障碍|残疾|轮椅",
    "control": "控制|操作间|阅片|出片",
    "patient": "患者|病人|病患|病员|病床|推床|病厕",
    "inpatient": "住院|病区|病房",
}
BY_TYPE = {
    "consult": {"consultation"}, "traffic": CIRC | {"hall"}, "support": SUPPORT,
    "entry": {"entrance", "vestibule"}, "staff": {"staff_support", "nurse_station"},
    "tech": {"laboratory", "examination", "imaging"}, "dirty": {"waste_handling"},
    "clean": {"sterile_supply"}, "logistics": {"hospital_logistics"},
    "pharmacy": {"pharmacy", "pharmacy_counter"}, "public": {"registration", "triage"},
}
ROLES = tuple(dict.fromkeys([*WORDS, *BY_TYPE]))


def inventory(rows):
    """Historical simulation trusts only a purpose label and use, never plan annotations."""
    result = []
    for r in rows:
        t = r["type"]
        name = unicodedata.normalize("NFKC", r["name"]).lower()
        # Discard locators including references such as 药房北侧. Do not use full names as IDs.
        name = re.split(r"[东西南北上下左右]侧|旁边|附近|对面|毗邻|相邻|楼梯前的", name)[-1]
        name = re.sub(r"\d+|[一二三四五六七八九十]+号?|分段|[栋层号#（）() ]", "", name)
        # Fixed purpose defaults, no observed open/closed or segmentation levels.
        level = {"vertical_core": "core_block", "corridor": "open_space",
                 "hall": "open_space", "unknown": "unknown"}.get(t, "room")
        raw = dict(type=t, name=name, level=level, scope="unclassified")
        sem = extract_space(raw, [], {}, NAMES, RULES)
        result.append(dict(space_id=r["space_id"], name=name,
                           **{k: sem[k] for k in ("type", "level", "functional_zone", "known", "scope")}))
    return result


def roles(r):
    return ({k for k, pattern in WORDS.items() if re.search(pattern, r["name"], re.I)}
            | {k for k, types in BY_TYPE.items() if r["type"] in types})

HISTORY = ("consult_share", "wait_share", "staff_share", "support_share", "dirty_share",
           "tech_share", "observed_region", "unit_area_share", "to_tech", "to_traffic",
           "to_logistics", "to_staff", "interface", "entry", "opening", "spine_share",
           "courtyard_floor", "area_share")
PAIR = ("stage1", "contact_demand", "inside", "across", "gateway", "service", "proposal", "walk2")
SERVICE = {"child", "female", "emergency", "inpatient", "infectious", "tech", "pharmacy"}
INTERFACE = ({"tech"}, {"traffic", "public"}, {"dirty", "clean", "logistics"}, {"staff"})


def observe(row):
    """Compute outcomes on a donor floor only. Never called on the recipient of this fit."""
    p, rooms = row["p"], row["nodes"]
    sid, ids = p.sample_id, p.space_ids
    view = read(C.ORG.ORG / sid / "training-view.json")
    clean = read(C.OLD.CLEAN / sid / "display_geometry.json")
    records = {r["space_id"]: r for r in view["records"]}
    groups = [records[i]["primary_organization_id"] if i in records else None for i in ids]
    assert all(g or (sid, i) == ("30", "S071") for g, i in zip(groups, ids))
    area = np.nan_to_num(row["geo"][:, 0])
    rs = [roles(r) for r in rooms]
    types = [r["type"] for r in rooms]
    entrances = {e["target"] for e in clean["entrance_directions"]}
    voids = sum(r["role"] == "courtyard_void_preserved" for r in clean["display_roles"])
    openings = {tuple(sorted((e["source"], e["target"]))) for e in clean["located_openings"]}
    by_group = defaultdict(list)
    for i, group in enumerate(groups):
        by_group[group].append(i)
    spine = sum(v for v, r in zip(area, rs) if "spine" in r)
    links = defaultdict(list)
    counts = Counter(types)
    outcomes = defaultdict(lambda: np.zeros(4))
    audit = Counter(rooms=len(ids), positive=len(p.positive_pairs), voids=voids,
                    multi_units=sum(len(v) > 1 for v in by_group.values()),
                    named_spine=int(spine > 0), entry_rooms=len(set(ids) & entrances))
    for a, b in p.positive_pairs:
        links[a].append(b)
        links[b].append(a)
        cross = groups[a] != groups[b]
        gate = cross and any("traffic" in rs[j] or ids[j] in entrances for j in (a, b))
        outcomes[tuple(sorted((types[a], types[b])))] += [1, not cross, cross, gate]
        audit.update(across=int(cross), gateway=int(gate),
                     located_positive=int(tuple(sorted((ids[a], ids[b]))) in openings))
        if cross:
            for k, kinds in enumerate(INTERFACE):
                audit[HISTORY[8+k]] += int(bool((rs[a] | rs[b]) & kinds))
    profiles = defaultdict(list)
    for i, ident in enumerate(ids):
        unit = by_group[groups[i]]
        composition = [sum(role in rs[j] for j in unit)/len(unit)
                       for role in ("consult", "wait", "staff", "support", "dirty", "tech")]
        observed = bool(records.get(ident, {}).get("original_observed_region_ids"))
        boundary = [j for j in links[i] if groups[j] != groups[i]]
        shares = [sum(bool(rs[j] & kinds) for j in boundary)/max(1, len(links[i]))
                  for kinds in INTERFACE]
        located = any(tuple(sorted((ident, ids[j]))) in openings for j in links[i])
        v = [*composition, observed, area[unit].sum(), *shares, bool(boundary),
             ident in entrances, located, spine, bool(voids), area[i]]
        assert len(v) == len(HISTORY)
        for key in (types[i], (types[i], tuple(sorted(rs[i])))):
            profiles[key].append(v)
        audit.update(observed=int(observed), multi_role=int(len(rs[i]) > 1))
    # Aggregate incidences per available stock, never negatives for missing pairs.
    rates = {}
    for a in counts:
        for b in counts:
            if a > b or (a == b and counts[a] < 2):
                continue
            opportunities = counts[a]*counts[b] if a != b else counts[a]*(counts[a]-1)/2
            rates[a, b] = outcomes[a, b] / np.sqrt(opportunities)
    return dict(nodes={k: np.mean(v, axis=0) for k, v in profiles.items()},
                pairs=rates, audit=dict(audit), spine=spine)


def fit_prior(donors, source, train, held):
    groups = {source[i] for i in train}
    if groups.intersection(source[i] for i in held):
        raise ValueError("Recipient source in historical fit")
    result = {"sources": sorted(groups)}
    for field in ("nodes", "pairs"):
        by = defaultdict(lambda: defaultdict(list))
        for sid in train:
            for key, v in donors[sid][field].items():
                by[key][source[sid]].append(v)
        fitted = {}
        for key, per in by.items():
            vals = np.stack([np.mean(v, axis=0) for v in per.values()])
            if len(vals) < 3:
                continue
            mean = vals.mean(0)
            if field == "pairs":
                hits = int((vals[:, 0] > 0).sum())
                if hits < 3:
                    continue
                mean = np.r_[mean[0], mean[1:]/mean[0], hits]
            fitted[key] = mean.tolist()
        result[field] = fitted
    return result


def describe(rows, prior, z):
    """Return 42 node and eight pair slots, with all anonymous alternatives tied."""
    n = len(rows)
    types = [r["type"] for r in rows]
    rs = [roles(r) for r in rows]
    counts = Counter(types)
    node = np.zeros((n, 42), np.float32)
    service = []
    for i, (r, t, rr) in enumerate(zip(rows, types, rs)):
        key = (t, tuple(sorted(rr)))
        hist = prior["nodes"].get(key, prior["nodes"].get(t, np.zeros(len(HISTORY))))
        labels = (rr & SERVICE) | set(department(r["name"])[1])
        service.append(labels)
        node[i] = [*(k in rr for k in ROLES), np.log1p(counts[t])/6, counts[t]/n, *hist]
    # Compare declared scopes only. Never bind a generic room to the first department.
    vocab = sorted(set().union(*service))
    mask = np.array([[v in s for v in vocab] for s in service], float)
    same = (mask @ mask.T) > 0
    # A department and the service it shares are different axes, not opposites.
    conflict = np.zeros((n, n), bool)
    for left, right in (("male", "female"), ("dirty", "clean")):
        side = np.array([int(left in r) - int(right in r) for r in rs])
        conflict |= np.outer(side, side) < 0
    match = np.where(conflict, -1., same.astype(float))
    table = sorted(counts)
    index = np.array([table.index(t) for t in types])
    rates = np.zeros((len(table), len(table), 4))
    for i, a in enumerate(table):
        for j, b in enumerate(table):
            v = prior["pairs"].get(tuple(sorted((a, b))))
            if v is None:
                continue
            size = counts[a]*counts[b] if a != b else max(1, counts[a]*(counts[a]-1)/2)
            rates[i, j] = [min(1, v[0]/np.sqrt(size)), *v[1:4]]
    demand, inside, across, gate = rates[index[:, None], index].transpose(2, 0, 1)
    # A role can serve several clients. The soft graph needs repeated historical evidence.
    affinity = demand * expit(z) * (1 + .5*match)
    incompatible = np.array(["infectious" in r for r in rs])
    affinity[conflict | (incompatible[:, None] != incompatible[None, :])] = 0
    ij = np.triu_indices(n, 1)
    weight = rank_weights(affinity[ij], min(2*n, len(ij[0])))[0]
    w = np.zeros((n, n))
    w[ij] = weight * affinity[ij]
    w += w.T.copy()
    d = (1 + w.sum(1))**-.5
    norm = d[:, None] * w * d[None, :]
    walk = norm @ norm.T
    q = np.stack([np.clip(z, -8, 8)/8, np.sqrt(demand), inside, across, gate,
                  match, np.sqrt(w), np.sqrt(walk)], axis=2).astype(np.float32)
    q[np.diag_indices(n)] = 0
    assert np.isfinite(q).all() and np.array_equal(q, q.transpose(1, 0, 2))
    return node, q

def batch_for(plan, rows, index, state, prior, raw):
    """Build on unlabeled design inputs. Supervision is attached by the caller afterwards."""
    assert not plan.positive_pairs and not plan.negative_pairs
    geo, org, semantics = state
    b, _ = C.ORG.hierarchical(plan, C.OLD.hist_features(plan, geo), C.ORG.profile(plan, org),
                              rows, semantics, index)
    graph, enriched = C.graph_v2(rows, rows, semantics)
    b, _ = X.T.make_typed(b, graph)
    b, _ = X.enrich(b, graph, enriched)
    n = len(rows)
    ctx = b.pair_features
    ij, logits = raw
    assert np.array_equal(b.candidates().numpy(), ij) and not ctx.bits[:, :, 16].any()
    z = np.zeros((n, n), np.float32)
    z[tuple(ij.T)] = z[tuple(ij.T[::-1])] = logits
    node, pair = describe(rows, prior, z)
    # Replace inherited group unions. Propagate only over actual inventory nodes.
    x = b.features[:n].clone()
    x[:, -42:] = torch.from_numpy(node)
    a, c, r, w, _ = ctx.typed
    use = (a < n) & (c < n)
    a, c = a[use], c[use]
    ctx.typed = (a, c, r[use], w[use], torch.bincount(c, minlength=n) > 0)
    ctx.confidence = ctx.confidence[use]
    ctx.degree = ctx.degree[:n]
    ctx.softbits = torch.from_numpy(pair)
    ctx.rule = torch.zeros((n, n))
    ctx.rule.index_put_((a, c), w[use]*ctx.confidence, accumulate=True)
    return replace(b, features=x, adjacency=b.adjacency[:n, :n])


def condition(b, mode="full"):
    """Same SoftNet shape for all controls. Base retains static context and stage-one logit."""
    c = copy(b.pair_features)
    x = b.features.clone()
    if mode != "full":
        x[:, -42 if mode == "base" else -len(HISTORY):] = 0
        c.softbits = c.softbits.clone()
        c.softbits[:, :, 1:5] = 0
        c.softbits[:, :, 6:] = 0
        if mode == "base":
            c.softbits[:, :, 5] = 0
    w = c.softbits[:, :, 6].square()
    a, d = torch.where(w > 0)
    c.proposal = (a, d, w[a, d], torch.bincount(a, minlength=len(x)).float())
    # Sufficient exchangeability test on node values and every directed message coefficient.
    bits = np.concatenate([c.bits.numpy(), c.softbits.numpy()], axis=2)
    field = SimpleNamespace(links=c.rule[None], logits=w)
    real = torch.cat((S.node62(x), c.degree[:, None]), dim=1).numpy()
    c.twin = mechanism.twins(real, field, bits)
    pairs = np.stack(np.triu_indices(len(x), 1), axis=1)
    c.classes = mechanism.row_id(np.sort(c.twin[pairs], axis=1))
    return replace(b, features=x, pair_features=c)


class InventoryFrequency(C.OLD.Freq):
    """Existing support/backoff estimator with fixed bins for continuous fields."""
    def encode(self, features, adjacency):
        x = S.node62(features)
        bits = torch.cat((x[:, :-42], x[:, -42:] > 0, x[:, -42:] >= .25), dim=1)
        return super().encode(bits, adjacency)

    def keys(self, enc, pairs):
        sig, use, c = enc
        q = c.softbits[tuple(pairs.T)]
        bits = torch.cat([c.select(pairs), q > 0, q >= .25, q < 0], dim=1)
        packed = np.packbits(bits.numpy().astype(np.uint8), axis=1)
        for (i, j), v in zip(pairs.tolist(), packed, strict=True):
            u = pair_key(use[i], use[j])
            k = v.tobytes().hex()
            yield u, (u, k), (pair_key(sig[i], sig[j]), k)


def tie_scores(scores, b):
    """Remove roundoff within true exchange classes before ranking, including validation."""
    cls = b.pair_features.classes
    s = scores.numpy()
    delta = mechanism.score_spread(cls, s)
    assert delta < 1e-4, (b.plan.sample_id, delta)
    avg = np.bincount(cls, weights=s)/np.bincount(cls)
    return torch.from_numpy(avg[cls].astype(np.float32)), delta


def diagnostics(b):
    c = b.pair_features
    ij = b.candidates().numpy()
    y = S.candidate_labels(b, ij)
    n = len(b.features)
    audit = dict(n=n, twins=int((np.bincount(c.twin)[c.twin] > 1).sum()),
                 classes=len(np.unique(c.classes)), **mechanism.ambiguous(c.classes, y, "input"))
    a = (c.rule.numpy() > 0)
    w = c.softbits[:, :, 6].numpy() > 0
    masks = {"recurrent": c.softbits[:, :, 1].numpy() > 0, "proposal": w}
    for key, adj in (("rule", a), ("expanded", a | w)):
        mat = adj.astype(float)
        step = mat @ mat
        masks[key] = (mat + step + step @ mat) > 0
    for k, m in masks.items():
        hit = m[tuple(ij.T)]
        audit[k] = dict(covered=int(m.any(1).sum()), pairs=int(hit.sum()),
                        positive=int(sum(y[hit] == 1)), negative=int(sum(y[hit] == 0)),
                        unknown=int(sum(y[hit] < 0)))
    return audit
