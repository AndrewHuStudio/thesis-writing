"""Deterministic tools operate on supplied data and return candidate artifacts."""

from decimal import Decimal, localcontext
from math import isfinite


def area_schedule(packet):
    rooms = packet["context"]["rooms"]
    if not rooms:
        raise ValueError("需要包含名称、数量和每间净面积的房间表")
    rows, subtotals = [], []
    for room in rooms:
        if not isinstance(room, dict):
            raise ValueError("房间条目需要对象")
        name, count, area = (room.get(key) for key in ("name", "count", "unit_m2"))
        if not isinstance(name, str) or not name.strip() or type(count) is not int or count < 1:
            raise ValueError("房间名称不能为空，数量必须是正整数")
        if type(area) not in (int, float) or area <= 0 or (type(area) is float and not isfinite(area)):
            raise ValueError("每间净面积必须是有限正数")
        subtotal = Decimal(count), Decimal(str(area))
        subtotals.append(subtotal)
        rows.append({"name": name, "count": count, "unit_m2": area})
    # Keep decimal addition exact even when different rows have widely separated scales.
    smallest_exponent = min(int(a.as_tuple().exponent) for _, a in subtotals)
    largest_digits = max(c.adjusted() + a.adjusted() + 2 for c, a in subtotals)
    with localcontext() as arithmetic:
        arithmetic.prec = max(arithmetic.prec, largest_digits - smallest_exponent + len(str(len(rows))))
        values = [count * area for count, area in subtotals]
        for row, value in zip(rows, values, strict=True):
            row["subtotal_m2"] = str(value)
        return {"rooms": rows, "net_m2": str(sum(values, Decimal(0)))}
