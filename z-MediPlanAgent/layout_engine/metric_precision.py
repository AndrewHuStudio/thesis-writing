"""Only remove floating representation noise, never construction gaps.

Physical calculations use metres. Nine decimal places is a nanometre
canonicalization solely for binary floating arithmetic; 1 mm remains 10^6
times larger and cannot be closed by this policy. Stored coordinates and
geometry hashes are not rewritten by measurement.
"""
from math import isfinite
from shapely import box as _box

PRECISION_DIGITS = 9


def coordinate(value):
    if not isfinite(value):
        raise ValueError("Non-finite metric coordinate")
    return round(value, PRECISION_DIGITS)


def same_axis(a, b):
    return coordinate(a) == coordinate(b)


def box(x, y, u, v, **kwargs):
    return _box(*(coordinate(k) for k in (x, y, u, v)), **kwargs)
