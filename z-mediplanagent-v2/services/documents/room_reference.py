"""Compare an adopted room count with a cited daily rate, independent of peak staffing."""
from collections import Counter
from fractions import Fraction
from math import ceil
import re
from unicodedata import normalize


RATE = re.compile(r"单间诊室日均诊疗人次可按(\d{1,4})人次/\(d[·⋅]间\)[~至–—-]"
                  r"(\d{1,4})人次/\(d[·⋅]间\)")


def room_rate_reference(row, daily):
    """Use one unambiguous range from a previously verified evidence record."""
    matches = RATE.findall("".join(normalize("NFKC", row["text"]).split()))
    if len(matches) != 1 or row["scope"] not in ("body", "commentary"):
        return None
    low, high = map(int, matches[0])
    if not 0 < low <= high:
        return None
    result = dict(visits_per_room_day=[low, high])
    if daily is not None:
        result["daily_rooms"] = [ceil(Fraction(str(daily)) / high), ceil(Fraction(str(daily)) / low)]
    return result


def room_rate_reviews(basis, rooms, evidence):
    """Compare whole department pools only. A position is not necessarily a room."""
    pools = {}
    for room in rooms:
        if room["positions"] > 0:
            pools.setdefault(room["department"], {})[room["id"]] = room["positions"]
    departments = basis.get("departments", ())
    occurrences = Counter(item["department"] for item in departments)
    eligible = {}
    for item in departments:
        department = item["department"]
        pool = pools.get(department)
        if pool and occurrences[department] == 1 and item.get("daily") is not None:
            eligible[frozenset(pool)] = item["daily"], sum(pool.values())
    reviews = []
    for i, decision in enumerate(basis.get("decisions", ())):
        if decision["decision"] != "apply" or decision["field"] != "count":
            continue
        row = evidence.get(decision["evidence_id"])
        ids = decision.get("room_ids", ())
        pool = eligible.get(frozenset(ids))
        if not row or not pool or len(set(ids)) != len(ids):
            continue
        daily, positions = pool
        reference = room_rate_reference(row, daily)
        if not reference:
            continue
        low, high = reference["daily_rooms"]
        count = len(ids)
        comparison = "below" if count < low else "above" if count > high else "within"
        reviews.append(dict(decision_index=i, planned_rooms=count, positions=positions,
                            daily_rooms=[low, high], comparison=comparison))
    return reviews
