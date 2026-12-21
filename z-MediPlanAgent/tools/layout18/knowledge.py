"""Conditional design clues from real outpatient hosts, independent of learned edges."""

import json
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
from statistics import fmean
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from tools.layout12.priors import SPLITS_SHA

SNAPSHOT = "8d1a0e2537b1d937911d9958cb92198ae51731ac8610c9af11c3df52aeafa01c"


@lru_cache(maxsize=1)
def _snapshot():
    path = ACCEPTANCE / "layout18/research/clinic.json"
    if path.exists():
        raw = path.read_bytes()
    else:
        with ZipFile(ROOT / "../docs/layout/layout18/evidence.zip") as z:
            name = "layout18/research/clinic.json"
            raw = z.read(name if name in z.namelist() else "research/clinic.json")
    if sha256(raw).hexdigest() != SNAPSHOT:
        raise ValueError("Clinic references changed. Verify the training survey before use.")
    rows = json.loads(raw)
    if (
        rows["sources"]["splits.json"] != SPLITS_SHA
        or len(rows["plans"]) != 88
        or any(p["split"] != "train" for p in rows["plans"].values())
    ):
        raise ValueError("Invalid clinic training partition")
    return rows


def _contact_rate(host, treatment):
    clinics, other = host["room_ids"], host["treatment_ids"]
    contacts = {frozenset(pair) for pair in host["contacts"]}
    pairs = ((a, b) for a in clinics for b in other) if treatment else combinations(clinics, 2)
    hits = [frozenset(pair) in contacts for pair in pairs]
    return fmean(hits) if hits else None


@lru_cache(maxsize=12)
def _estimate(n):
    data = _snapshot()
    # Grow the bandwidth until we have enough independent drawings for each main measure.
    for radius in range(13):
        rows = [r for r in data["hosts"] if abs(len(r["room_ids"]) - n) <= radius]
        if (len({r["plan"] for r in rows}) >= 10
                and len({r["plan"] for r in rows if r["opposed"] is not None}) >= 5
                and len({r["plan"] for r in rows if r["exterior"]}) >= 5):
            break
    else:
        raise ValueError("Insufficient comparable clinical plans")

    support = {}

    def rate(key, metric):
        grouped = defaultdict(list)
        for r in rows:
            value = metric(r)
            if value is not None:
                grouped[r["plan"]].append((float(value), 1 / (1 + abs(n - len(r["room_ids"])))))
        # A drawing with many wings should not dominate just because of its subdivision.
        support[key] = len(grouped)
        if not grouped:
            return None
        means, weights = [], []
        for pairs in grouped.values():
            values, w = zip(*pairs, strict=True)
            means.append(fmean(values, weights=w))
            weights.append(max(w))
        return round(fmean(means, weights=weights), 5)

    return {
        "load": n,
        "radius": radius,
        "hosts": [r["plan"] + "/" + r["host"] for r in rows],
        "wait_rate": rate("waiting", lambda r: r["waiting"]),
        "exterior_rate": rate("exterior", lambda r: fmean(r["exterior"]) if r["exterior"] else None),
        "opposed_rate": rate("opposed", lambda r: r["opposed"]),
        "treatment_wait_rate": rate("treatment", lambda r: r["waiting"] if r["treatment_ids"] else None),
        "bank_contact": rate("bank_contact", lambda r: _contact_rate(r, False)),
        "procedure_contact": rate("procedure_contact", lambda r: _contact_rate(r, True)),
        "support": support,
        **data["dimensions"],
        "source": SNAPSHOT,
    }


def clinic_profile(n: int) -> dict:
    """Retrieve observed host tendencies, not probabilities of clinical necessity."""
    if type(n) is not int or not 1 <= n <= 12:
        raise ValueError("Expected 1–12 consultations in a single unit")
    return deepcopy(_estimate(n))


def apply_priors(c: dict) -> dict:
    """Return a design copy. Keep the target ledger and all required relationships unchanged."""
    result = deepcopy(c)
    if "precedents" in c:
        raise ValueError("Clinic preferences already applied")
    profiles = result["precedents"] = {k: clinic_profile(n) for k, n in c["departments"].items()}
    for r in result["schedule"]:
        if r["sector"] != "bank" or not r.get("adjustable"):
            continue
        hints = profiles[r["group"]]
        if r["use"] == "ordinary":
            # Gross door-side extents from only three drawings have limited leverage.
            w, d = hints["front_m"], hints["depth_m"]
            target = 0.8 * r["desired"] + 0.2 * w * d
            r["desired"] = round(max(r["min_area"], min(r["max_area"], target)), 3)
            r["aspect"] = round(0.8 * r["aspect"] + 0.2 * max(w / d, d / w), 5)
        basis = r["basis"]
        treatment = r["kind"] == "treatment"
        signal = hints["treatment_wait_rate"] if treatment else hints["wait_rate"]
        if signal is not None and (not treatment or hints["support"]["treatment"] >= 3):
            basis["entry"] = round(0.75 * basis["entry"] + 0.25 * (1 - signal), 5)
        for kind in ("consultation", "treatment"):
            if treatment and kind == "treatment":
                continue
            key = "procedure_contact" if treatment or kind == "treatment" else "bank_contact"
            if hints["support"][key] >= 3:
                # Contacts between rooms already on a common host only bias proximity.
                basis["affinity"][kind] = round(basis["affinity"].get(kind, 0) + 0.25 * hints[key], 5)
    return result
