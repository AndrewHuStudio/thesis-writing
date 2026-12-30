"""Audit the declared service pool of each department in visits and hours."""
from fractions import Fraction
import math


def _number(value):
    if type(value) not in (int, float):
        return None
    if abs(value) > 1e308 or not math.isfinite(value):
        return None
    return Fraction(str(value))


def _display(value):
    if value.denominator == 1:
        return int(value)
    return float(value)


def position_bounds(daily, peak, hours, rate):
    """Integer work positions needed to cover both operating windows."""
    day_count = math.ceil(daily / (hours * rate))
    peak_count = math.ceil(peak / rate)
    return dict(daily=day_count, peak=peak_count, required=max(day_count, peak_count))


def audit(basis, rooms):
    issues = []
    report = {"issues": issues, "departments": []}

    def problem(path, code, **detail):
        issues.append(dict(path=path, code=code, owner="Analyst", **detail))

    def number(item, key, prefix="", *, positive=False):
        value = _number(item.get(key))
        if value is None or value < 0 or (positive and not value):
            problem(prefix + key, "positive_number" if positive else "nonnegative_number")
            return None
        return value

    rows = basis.get("departments")
    if not isinstance(rows, list) or not rows:
        problem("departments", "missing")
        return report

    # Downstream service contacts need independent capacity, not a second
    # entry into the count of unique visits to this floor.
    visits = [row for row in rows if not row.get("service")]
    if not visits:
        problem("departments", "missing")
        return report

    def target(key):
        if key in basis:
            return number(basis, key, positive=True)
        parts = [_number(row.get(key)) for row in visits]
        if None in parts:
            problem(key, "missing")
            return None
        total = sum(parts)
        if total <= 0:
            problem(key, "positive_number")
            return None
        return total

    daily = target("daily")
    first = target("first_peak")

    positions = {}
    pools = {}
    for i, room in enumerate(rooms):
        count = room.get("positions")
        dept = room.get("department")
        if type(count) is not int or count < 0:
            problem(f"rooms[{i}].positions", "nonnegative_integer")
        elif count:
            positions[dept] = positions.get(dept, 0) + count
            pools.setdefault(dept, []).append(room["id"])

    seen = set()
    daily_parts, first_parts = [], []
    for i, row in enumerate(rows):
        prefix = f"departments[{i}]."
        dept = row.get("department")
        if not isinstance(dept, str) or not dept.strip() or dept in seen:
            problem(prefix + "department", "missing_or_duplicate_department")
            continue
        seen.add(dept)
        if not isinstance(row.get("source"), str) or not row["source"].strip():
            problem(prefix + "source", "missing_evidence", department=dept)

        arrivals = number(row, "first_peak", prefix)
        extra = number(row, "other_peak", prefix) if "other_peak" in row else 0
        if arrivals is not None and not row.get("service"):
            first_parts.append(arrivals)

        allocated = None
        if "daily" in row or "daily_share" not in row:
            allocated = number(row, "daily", prefix)
        if "daily_share" in row:
            share = number(row, "daily_share", prefix)
            if share is not None and daily is not None:
                if share > 1:
                    problem(prefix + "daily_share", "share_above_one")
                expected = daily * share
                if allocated is not None and allocated != expected:
                    problem(prefix + "daily", "share_mismatch", expected=_display(expected),
                            actual=_display(allocated))
                if "daily" not in row:
                    allocated = expected
        if allocated is not None and not row.get("service"):
            daily_parts.append(allocated)

        minutes = rate = None
        if "minutes" in row or "hourly_per_position" not in row:
            minutes = number(row, "minutes", prefix, positive=True)
        if "hourly_per_position" in row:
            rate = number(row, "hourly_per_position", prefix, positive=True)
        if minutes and rate and minutes * rate != 60:
            problem(prefix + "hourly_per_position", "reciprocal_mismatch",
                    expected=_display(60 / minutes), actual=_display(rate), department=dept)
            continue
        if not (minutes or rate) or None in (arrivals, extra, allocated):
            continue
        minutes = minutes or 60 / rate
        rate = rate or 60 / minutes
        load = arrivals + extra
        count = positions.get(dept, 0)
        supply = count * rate
        required = math.ceil(load / rate)
        item = dict(department=dept, daily=_display(allocated), first_peak=_display(arrivals),
                    peak_load=_display(load), positions=count, room_ids=pools.get(dept, []),
                    minutes=_display(minutes), hourly_per_position=_display(rate),
                    hourly_capacity=_display(supply), required_positions=required)
        if load > supply:
            problem(prefix + "first_peak", "hourly_shortage", department=dept,
                    rooms=item["room_ids"], required_positions=required,
                    shortfall=_display(load - supply))
        if "hours" in row:
            hours = number(row, "hours", prefix, positive=True)
            if hours is not None:
                if hours > 24:
                    problem(prefix + "hours", "outside_one_day")
                item["daily_capacity"] = _display(supply * hours)
                item["required_positions"] = position_bounds(allocated, load, hours, rate)["required"]
                if supply * hours < allocated:
                    problem(prefix + "daily", "daily_shortage", department=dept,
                            shortfall=_display(allocated - supply * hours))
        report["departments"].append(item)

    for dept in positions.keys() - seen:
        problem("rooms", "unassigned_positions", department=dept, rooms=pools[dept])
    for key, expected, parts in (("daily", daily, daily_parts), ("first_peak", first, first_parts)):
        if len(parts) == len(visits):
            total = sum(parts)
            report[key] = _display(total)
            if expected is not None and total != expected:
                problem(key, "total_mismatch", expected=_display(expected), actual=_display(total),
                        difference=_display(total - expected))
    return report
